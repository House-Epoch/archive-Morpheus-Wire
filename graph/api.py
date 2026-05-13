"""
Graph API — Morpheus's Tool Belt
==================================

Python functions that Morpheus calls to manage the narrative graph.
These are the database operations: query, upsert, wire edges,
detect conflicts, trace errors, and surgically correct them.

Each function operates on the in-memory NarrativeGraph and the
GraphStore handles persistence. Morpheus calls these via Python
skills (bash tool calls to Python scripts that import this module).

Design principle: Morpheus is a database manager, not just a
text generator. These tools give it the precision to trace any
data point back to its source and fix errors without burning
down the graph.
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from itertools import chain
from typing import Any, Optional
import re
import weakref

from pydantic import ValidationError

from .errors import GraphSchemaDriftError
from .schema import (
    NarrativeGraph,
    CastNode, FrameCastVisible,
    LocationNode,
    PropNode, FramePropVisible,
    BeatNode, FrameNode, FrameDialogueEnvironment, FrameDialogueTurn,
    GraphEdge, EdgeType, Provenance, canonical_edge_id,
)
from .frame_prompt_packet import (
    FrameAudioBeat,
    FrameAudioTurn,
    FrameNeighborBeat,
    FramePromptPacket,
)
from .frame_dialogue import (
    dialogue_records_by_id,
    frame_dialogue_id,
    frame_dialogue_records,
    iter_frame_dialogue_records,
)
from .store import GraphStore


def _raise_schema_drift(
    exc: ValidationError, *, schema_class: str, context: str
) -> GraphSchemaDriftError:
    """Translate a pydantic.ValidationError into a GraphSchemaDriftError.

    Mirrors the helper in ``graph/store.py`` so every ``model_validate``
    site in the graph layer surfaces the same structured exception type to
    the worker classifier (Pillar 2.4D).
    """
    errors = exc.errors()
    first = errors[0] if errors else None
    field_path = None
    error_msg = None
    if first is not None:
        loc = first.get("loc") or ()
        field_path = ".".join(str(part) for part in loc) or None
        error_msg = first.get("msg") or None
    return GraphSchemaDriftError(
        f"{schema_class} schema drift during {context}",
        schema_class=schema_class,
        field_path=field_path,
        error_msg=error_msg,
    )


# ============================================================================
# Cross-Service Correlation Tracing (Pillar 1.3)
# ============================================================================
#
# A shared correlation_id (UUID4) threads through every request from the web
# gateway -> pipeline_events row -> dispatched job payload -> worker logs.
# Operators use the ID to jump from a truncated 4000-char SQL row in the UI to
# the full stack trace in Railway stdout:
#
#     grep <correlation_id> <railway_stdout_log>
#
# This block is imported by server.py and workers/supabase_pipeline_worker.py
# so both services speak the same tracing vocabulary. It intentionally has no
# dependency on runtime_logging or supabase_persistence: it is pure stdlib so
# it can be imported at any point during boot without creating cycles. See
# AGENT_READ_HERE_FIRST/OBSERVABILITY.md section 1.3 for the operator drill.

# ContextVar-backed trace state. Empty string means "not set" (ContextVar
# treats LookupError as not-configured; we use "" instead so every call site
# can treat it as falsy without a try/except).
correlation_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "morpheus_correlation_id", default=""
)
service_origin_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "morpheus_service_origin", default=""
)


def new_correlation_id() -> str:
    """Return a fresh UUID4 hex string for a new request/job.

    Hex (no dashes) so it greps cleanly and fits comfortably in log prefixes.
    """
    return uuid.uuid4().hex


def current_correlation_id() -> str:
    """Return the currently-bound correlation_id, or empty string if unset."""
    try:
        return correlation_id_var.get() or ""
    except LookupError:
        return ""


def current_service_origin() -> str:
    """Return the currently-bound service_origin (``"web"``/``"worker"``)."""
    try:
        return service_origin_var.get() or ""
    except LookupError:
        return ""


# Pillar 3.1 — Server-owned trace IDs.
#
# Prior to 2026-04-24 a non-empty client-supplied ``X-Correlation-ID``
# header was used verbatim as the authoritative trace identifier. That
# turned the header into a trust boundary: a malicious or buggy client
# could collide IDs with a privileged session, poison logs, or smuggle
# arbitrary strings into the JSONB ``details`` column. The new policy:
#
#   * The gateway ALWAYS mints the authoritative ``correlation_id``
#     (UUID4 hex). Client headers are recorded as a CLAIM, never used.
#   * The legacy "trust the header" behaviour is gated behind the env
#     var ``MORPHEUSWIRE_TRUST_CLIENT_CORRELATION_ID=1`` so test fixtures
#     that need to assert end-to-end propagation can flip it on.
#   * The client claim still travels through ``trace_fields()`` as
#     ``client_cid_claim`` so on-call can correlate "what the browser
#     thought the ID was" with the server-owned authoritative value.
#
# See AGENT_READ_HERE_FIRST/OBSERVABILITY.md "Server-owned trace IDs".

TRUST_CLIENT_CORRELATION_ID: bool = (
    os.getenv("MORPHEUSWIRE_TRUST_CLIENT_CORRELATION_ID", "").strip().lower()
    in {"1", "true", "yes", "on"}
)

# ContextVar holding the most recent client-supplied correlation_id claim
# (whatever the inbound header carried). Logged for debugging only — never
# promoted to the authoritative ``correlation_id`` unless the trust flag
# is explicitly enabled.
client_cid_claim_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "morpheus_client_cid_claim", default=""
)


def bind_correlation_id(
    correlation_id: str | None,
    service_origin: str,
    *,
    trusted: bool = False,
) -> tuple[contextvars.Token, contextvars.Token]:
    """Bind correlation_id + service_origin for the current async task.

    Returns a pair of tokens that callers MAY pass to
    :func:`reset_correlation_id` to restore the previous values. Middleware
    and job-claim sites use the returned tokens in a try/finally so context
    never leaks between requests/jobs.

    Pillar 3.1 trust-policy change: the supplied ``correlation_id`` is now
    treated as an UNTRUSTED CLAIM unless the module-level
    :data:`TRUST_CLIENT_CORRELATION_ID` flag is enabled. The authoritative
    ID returned through :func:`current_correlation_id` is ALWAYS a fresh
    server-minted UUID4. The original claim is preserved in
    :data:`client_cid_claim_var` and surfaces in :func:`trace_fields` as
    ``client_cid_claim`` so it remains greppable for support cases.

    Backwards compatibility:
      * Trusted server-side callers (worker job claim re-binding from a
        Supabase-DB-stored payload) can opt back in by setting the env
        var ``MORPHEUSWIRE_TRUST_CLIENT_CORRELATION_ID=1`` OR by passing
        a value AFTER setting that flag in process startup.
      * Public function signature is unchanged.
    """
    raw = correlation_id.strip() if isinstance(correlation_id, str) else ""
    # Always mint a fresh server-owned ID; only override when trust is
    # explicitly enabled AND a non-empty value was provided. The ``trusted``
    # kwarg is the server-internal escape hatch the worker uses when
    # re-binding from a job payload that was previously written to
    # screenwire_pipeline_jobs by the gateway — that value is server-owned
    # by construction (it never crossed an untrusted boundary), so honoring
    # it here preserves the cross-service trace chain.
    if (TRUST_CLIENT_CORRELATION_ID or trusted) and raw:
        cid = raw
        client_logged = "" if raw == "" else raw
    else:
        cid = new_correlation_id()
        client_logged = raw  # may be empty (no header was present)
        if raw:
            # Stamp a structured warning the first time we see a claim
            # that conflicts with the now-authoritative server cid. This
            # is the "client tried to set the trace id" signal that
            # security review will want to grep for.
            try:
                logging.getLogger("graph.api").info(
                    "client_provided_cid claim=%s authoritative=%s trusted=%s",
                    raw[:64], cid, TRUST_CLIENT_CORRELATION_ID,
                )
            except Exception as _exc:
                logging.getLogger("graph.api").debug("CID security log failed: %s", _exc, exc_info=True)

    # Always update the claim ContextVar — even when empty — so a fresh
    # request never inherits the previous request's claim through stale
    # state. The reset path below restores prior values via the tokens.
    try:
        client_cid_claim_var.set(client_logged)
    except Exception as _exc:
        logging.getLogger("graph.api").debug("CID claim ContextVar set failed: %s", _exc, exc_info=True)

    origin = (service_origin or "").strip()
    return (
        correlation_id_var.set(cid),
        service_origin_var.set(origin),
    )


def reset_correlation_id(
    tokens: tuple[contextvars.Token, contextvars.Token] | None,
) -> None:
    """Reset both ContextVars from the tokens returned by ``bind_correlation_id``."""
    if not tokens:
        return
    cid_token, origin_token = tokens
    try:
        correlation_id_var.reset(cid_token)
    except (ValueError, LookupError):
        pass
    try:
        service_origin_var.reset(origin_token)
    except (ValueError, LookupError):
        pass


def trace_fields() -> dict[str, str]:
    """Return the canonical trace bundle for pipeline_events ``details``.

    Pillar 1.3 baseline keys (always present):

    * ``correlation_id`` — server-owned UUID4 hex (Pillar 3.1: the gateway
      now mints this; the client header is no longer trusted).
    * ``service_origin`` — ``"web"`` or ``"worker"``.
    * ``timestamp_utc`` — ISO-8601 wall clock at log-build time.

    Pillar 3.1 additions (best-effort, present only when populated):

    * ``traceparent`` — W3C trace-context string for the active OTel
      span. Empty string when OTel has not been configured (local dev,
      tests, boot before configure_otel ran).
    * ``client_cid_claim`` — the original ``X-Correlation-ID`` value the
      client sent, retained for support drills. Empty string when the
      client did not send one. NEVER promoted to ``correlation_id``.

    Missing values are the empty string rather than absent so JSONB
    field checks stay simple.
    """
    bundle: dict[str, str] = {
        "correlation_id": current_correlation_id(),
        "service_origin": current_service_origin(),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }
    # W3C traceparent — best-effort. Inline import keeps the legacy
    # graph.api import surface free of an OTel dependency.
    try:
        from observability.otel_setup import get_traceparent  # local import
        traceparent = get_traceparent() or ""
    except Exception:
        traceparent = ""
    bundle["traceparent"] = traceparent

    try:
        bundle["client_cid_claim"] = client_cid_claim_var.get() or ""
    except LookupError:
        bundle["client_cid_claim"] = ""
    return bundle


class CorrelationLogFilter(logging.Filter):
    """Prefix every log record with ``[cid=<hex>]`` so ``grep <id>`` works.

    Installed on the root logger at web gateway and worker startup so every
    stdout line carries the active request/job correlation_id — the same ID
    that lands in the pipeline_events JSONB ``details.correlation_id``
    column. Records emitted outside a bound request (boot, idle polling)
    are passed through unchanged rather than stamped with an empty prefix.
    """

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: D401
        cid = current_correlation_id()
        # Pillar 3.1 — also stamp the active OTel span identifiers when
        # available. We do this BEFORE the early-return on empty cid so
        # spans emitted outside a bound request (boot probes, idle
        # polling) still propagate trace_id/span_id to the JSON payload.
        try:
            from observability.otel_setup import current_trace_and_span_ids
            trace_id, span_id = current_trace_and_span_ids()
        except Exception:
            trace_id, span_id = "", ""
        if trace_id:
            record.trace_id = trace_id
        if span_id:
            record.span_id = span_id

        if not cid:
            return True
        # The JSON formatter (runtime_logging.StructuredFormatter) calls
        # record.getMessage() which applies args to msg. Stamping record.msg
        # before formatting keeps the prefix in both the JSON payload's
        # ``message`` field and the text-mode line.
        try:
            existing = str(record.msg)
        except Exception:
            return True
        if existing.startswith("[cid="):
            return True
        record.msg = f"[cid={cid}] {existing}"
        # Also surface on the record itself so downstream handlers that
        # serialize record.__dict__ (Railway stdout, file handler) see it.
        record.correlation_id = cid
        return True


def install_correlation_log_filter(logger: logging.Logger | None = None) -> None:
    """Attach :class:`CorrelationLogFilter` to ``logger`` (defaults to root).

    Idempotent: repeated calls never stack duplicate filters.
    """
    target = logger if logger is not None else logging.getLogger()
    for existing in target.filters:
        if isinstance(existing, CorrelationLogFilter):
            return
    target.addFilter(CorrelationLogFilter())
    # Also attach to each existing handler so records that go directly to a
    # handler (rather than propagating through the logger tree) still get
    # stamped. New handlers added later will pick up the logger-level filter.
    for handler in target.handlers:
        has_filter = any(isinstance(f, CorrelationLogFilter) for f in handler.filters)
        if not has_filter:
            handler.addFilter(CorrelationLogFilter())


# --------------------------------------------------------------------------
# End of cross-service correlation tracing block
# --------------------------------------------------------------------------


_SCREEN_CONTEXT_TOKENS = (
    "screen",
    "laptop",
    "virtual window",
    "video feed",
    "camera",
    "chat",
    "screen within screen",
    "inset",
)
_SCREEN_HUMAN_TOKENS = (
    "smile",
    "smiles",
    "speaking",
    "listener",
    "face",
    "gesturing",
    "brightening",
    "leans forward",
    "impatient",
    "serenely",
)
_HAND_ACTION_TOKENS = (
    "hand",
    "hands",
    "finger",
    "fingers",
    "thumb",
    "forefinger",
)
_SINGLE_SUBJECT_VISIBLE_TOKENS = (
    "single person",
    "single speaker",
    "isolated framing",
    "clean single",
    "single subject",
    "no other people visible",
)
_COLLECTIVE_VISIBLE_TOKENS = (
    "group",
    "everyone",
    "everybody",
    "all together",
    "cluster",
    "ensemble",
    "in unison",
    "chants",
    "chanting",
    "crowd",
    "huddle",
    "tightens together",
)
_NUMBER_WORDS = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
}
_GROUP_OF_RE = re.compile(
    r"\b(?:group|ensemble|cluster|crowd)\s+of\s+(\d+|"
    + "|".join(_NUMBER_WORDS.keys())
    + r")\b",
    re.IGNORECASE,
)
_GRAPH_INDEX_CACHE: dict[int, tuple[weakref.ReferenceType, str, dict[str, Any]]] = {}


# ═══════════════════════════════════════════════════════════════════════════════
# QUERY OPERATIONS
# ═══════════════════════════════════════════════════════════════════════════════


def query_graph(
    graph: NarrativeGraph,
    node_type: str,
    filters: Optional[dict[str, Any]] = None,
) -> list[dict]:
    """Query graph nodes by type with optional field filters.

    node_type: "cast", "location", "prop", "beat", "scene", "frame", "dialogue",
               "storyboard_grid"
    filters: dict of field_name → value to match (exact match)

    Returns list of matching nodes as dicts.

    Examples:
        query_graph(g, "cast", {"name": "Mei"})
        query_graph(g, "frame", {"beat_id": "beat_02"})
    """
    if node_type == "dialogue":
        results = []
        for node_dict in iter_frame_dialogue_records(graph):
            if filters:
                match = True
                for field, value in filters.items():
                    if node_dict.get(field) != value:
                        match = False
                        break
                if not match:
                    continue
            results.append(node_dict)
        return results

    registry_map = {
        "cast": graph.cast,
        "location": graph.locations,
        "prop": graph.props,
        "beat": graph.beats,
        "scene": graph.beats,
        "frame": graph.frames,
        "storyboard_grid": graph.storyboard_grids,
    }

    registry = registry_map.get(node_type)
    if registry is None:
        raise ValueError(f"Unknown node_type: {node_type}. Valid: {list(registry_map.keys())}")

    results = []
    for key, node in registry.items():
        node_dict = node.model_dump(mode="json") if hasattr(node, "model_dump") else node
        if filters:
            match = True
            for field, value in filters.items():
                node_value = node_dict.get(field)
                if node_value is None and hasattr(node, field):
                    node_value = getattr(node, field)
                if node_value != value:
                    match = False
                    break
            if not match:
                continue
        results.append(node_dict)

    return results


def _graph_index_signature(graph: NarrativeGraph) -> str:
    """Return a content hash that captures in-place mutations.

    The old length-based signature returned identical tuples when a frame's
    direct cast/prop records were mutated in-place without changing counts.
    This caused _get_graph_indexes to serve stale cached data, which
    propagated wrong visible_cast_ids into build_shot_packet and continuity
    checks.

    Fix: hash the raw model data so any field mutation invalidates the cache.
    """
    from graph.store import _raw_model_data
    import hashlib

    raw = _raw_model_data(graph)
    # Only hash the mutable registries that affect indexes; this keeps the
    # hash cheap while still catching in-place mutations.
    keys = ["frames", "frame_order", "dialogue", "edges"]
    payload = json.dumps({k: raw.get(k) for k in keys}, sort_keys=True, default=str)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def _frame_span_ids_from_index(
    graph: NarrativeGraph,
    start_frame: str,
    end_frame: str,
    frame_order_index: dict[str, int],
) -> list[str]:
    if not start_frame:
        return []
    if start_frame == end_frame or not end_frame:
        return [start_frame]
    start_index = frame_order_index.get(start_frame)
    end_index = frame_order_index.get(end_frame)
    if start_index is None or end_index is None:
        return [start_frame]
    if end_index < start_index:
        start_index, end_index = end_index, start_index
    return list(graph.frame_order[start_index : end_index + 1])


def _dialogue_frame_ids_for_index(
    graph: NarrativeGraph,
    dialogue_record: dict[str, Any],
    frame_order_index: dict[str, int],
) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()

    for frame_id in _frame_span_ids_from_index(
        graph,
        str(dialogue_record.get("start_frame") or dialogue_record.get("frame_id") or ""),
        str(dialogue_record.get("end_frame") or dialogue_record.get("start_frame") or dialogue_record.get("frame_id") or ""),
        frame_order_index,
    ):
        if frame_id and frame_id not in seen:
            ordered.append(frame_id)
            seen.add(frame_id)

    segments = sorted(
        list(dialogue_record.get("frame_segments") or []),
        key=lambda segment: int(
            (segment.get("order") if isinstance(segment, dict) else getattr(segment, "order", 0))
            or 0
        ),
    )
    for segment in segments:
        frame_id = str(
            (segment.get("frame_id") if isinstance(segment, dict) else getattr(segment, "frame_id", ""))
            or ""
        ).strip()
        if frame_id and frame_id not in seen:
            ordered.append(frame_id)
            seen.add(frame_id)

    for frame_id in list(dialogue_record.get("reaction_frame_ids") or []):
        frame_id = str(frame_id or "").strip()
        if frame_id and frame_id not in seen:
            ordered.append(frame_id)
            seen.add(frame_id)

    primary_frame = str(dialogue_record.get("primary_visual_frame") or dialogue_record.get("frame_id") or "").strip()
    if primary_frame and primary_frame not in seen:
        ordered.append(primary_frame)

    return ordered


def _get_graph_indexes(graph: NarrativeGraph) -> dict[str, Any]:
    cache_key = id(graph)
    signature = _graph_index_signature(graph)
    cached = _GRAPH_INDEX_CACHE.get(cache_key)
    if cached is not None:
        cached_ref, cached_signature, cached_indexes = cached
        if cached_ref() is graph and cached_signature == signature:
            return cached_indexes
        _GRAPH_INDEX_CACHE.pop(cache_key, None)

    if len(_GRAPH_INDEX_CACHE) > 32:
        _GRAPH_INDEX_CACHE.clear()

    cast_records_by_frame: dict[str, list[FrameCastVisible]] = defaultdict(list)
    prop_records_by_frame: dict[str, list[FramePropVisible]] = defaultdict(list)
    for frame_id, frame in graph.frames.items():
        cast_records_by_frame[str(frame_id)].extend(list(getattr(frame, "cast_visible", []) or []))
        prop_records_by_frame[str(frame_id)].extend(list(getattr(frame, "prop_visible", []) or []))
    for records in cast_records_by_frame.values():
        records.sort(key=lambda item: (str(item.cast_id), str(getattr(item, "frame_role", ""))))
    for records in prop_records_by_frame.values():
        records.sort(key=lambda item: str(item.prop_id))

    frame_order_index = {frame_id: index for index, frame_id in enumerate(graph.frame_order)}

    dialogue_ids_by_frame: dict[str, list[str]] = defaultdict(list)
    for dialogue in iter_frame_dialogue_records(graph):
        dialogue_id = str(dialogue.get("dialogue_id") or "").strip()
        if not dialogue_id:
            continue
        for frame_id in _dialogue_frame_ids_for_index(graph, dialogue, frame_order_index):
            if dialogue_id not in dialogue_ids_by_frame[frame_id]:
                dialogue_ids_by_frame[frame_id].append(dialogue_id)

    indexes = {
        "cast_records_by_frame": cast_records_by_frame,
        "prop_records_by_frame": prop_records_by_frame,
        "frame_order_index": frame_order_index,
        "dialogue_ids_by_frame": dialogue_ids_by_frame,
    }
    _GRAPH_INDEX_CACHE[cache_key] = (weakref.ref(graph), signature, indexes)
    return indexes


def get_frame_cast_records(
    graph: NarrativeGraph,
    frame_id: str,
) -> list[FrameCastVisible]:
    """Return frame-owned cast visibility/state records."""
    if graph.frames.get(frame_id) is None:
        raise KeyError(f"Frame {frame_id} not found in graph")
    indexes = _get_graph_indexes(graph)
    return list(indexes["cast_records_by_frame"].get(frame_id, []))


def get_frame_prop_records(
    graph: NarrativeGraph,
    frame_id: str,
) -> list[FramePropVisible]:
    """Return frame-owned prop visibility/state records."""
    if graph.frames.get(frame_id) is None:
        raise KeyError(f"Frame {frame_id} not found in graph")
    indexes = _get_graph_indexes(graph)
    return list(indexes["prop_records_by_frame"].get(frame_id, []))


def get_frame_location_state(
    graph: NarrativeGraph,
    frame_id: str,
    location_id: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    """Return frame-owned location mutation fields, if any are present."""
    frame = graph.frames.get(frame_id)
    if frame is None:
        raise KeyError(f"Frame {frame_id} not found in graph")
    resolved_location_id = location_id or frame.location_id
    if not resolved_location_id:
        return None
    state = {
        "location_id": resolved_location_id,
        "frame_id": frame_id,
        "condition_modifiers": list(getattr(frame, "location_condition_modifiers", []) or []),
        "atmosphere_override": getattr(frame, "location_atmosphere_override", "") or "",
        "lighting_override": getattr(frame, "location_lighting_override", "") or "",
        "damage_level": getattr(frame, "location_damage_level", "") or "none",
    }
    if (
        state["condition_modifiers"]
        or state["atmosphere_override"]
        or state["lighting_override"]
        or state["damage_level"] != "none"
    ):
        return state
    return None


def get_frame_context(graph: NarrativeGraph, frame_id: str) -> dict:
    """Get the complete context packet for a frame — everything a
    prompt builder or downstream agent needs in a single read.

    Returns a dict with:
        frame: the FrameNode
        scene: the parent BeatNode
        cast: list of CastNode dicts for characters in this frame
        cast_states: list of frame-owned cast visibility/state records
        location: the LocationNode for this frame
        location_state: frame-owned location mutation dict if present, else None
        props: list of PropNode dicts for props in this frame
        prop_states: list of frame-owned prop visibility/state records
        dialogue: list of dialogue record dicts audible during this frame
        adjacent_frames: {previous: FrameNode or None, next: FrameNode or None}
        world: WorldContext
        visual: VisualDirection
    """
    frame = graph.frames.get(frame_id)
    if frame is None:
        raise KeyError(f"Frame {frame_id} not found in graph")
    indexes = _get_graph_indexes(graph)

    # Parent beat, returned under the legacy "scene" key for callers that
    # have not migrated their context packet reads yet.
    scene = graph.beats.get(frame.beat_id)

    # Cast nodes + frame records
    frame_cast_states = get_frame_cast_records(graph, frame_id)
    cast_ids_in_frame = [cs.cast_id for cs in frame_cast_states]
    cast_nodes = [graph.cast[cid].model_dump() for cid in cast_ids_in_frame if cid in graph.cast]
    cast_states = [cs.model_dump() for cs in frame_cast_states]

    # Location + state
    loc_node = None
    if frame.location_id:
        loc_node = graph.locations.get(frame.location_id) or (getattr(graph, "sublocations", {}) or {}).get(frame.location_id)
    loc_state = get_frame_location_state(graph, frame_id)

    # Props + state records
    frame_prop_states = get_frame_prop_records(graph, frame_id)
    all_prop_ids = list({ps.prop_id for ps in frame_prop_states})
    prop_nodes = [graph.props[pid].model_dump() for pid in all_prop_ids if pid in graph.props]
    prop_states = [ps.model_dump() for ps in frame_prop_states]

    # Dialogue for this frame — each frame gets its unique chunk of any
    # multi-frame dialogue.  No words are repeated across frames.
    dialogue_by_id: dict[str, dict] = {
        record["dialogue_id"]: record
        for record in frame_dialogue_records(graph, frame_id)
        if record.get("dialogue_id")
    }
    records_by_dialogue_id = dialogue_records_by_id(graph)
    dialogue_ids_for_frame: list[str] = []
    seen_dialogue_ids: set[str] = set()
    for dialogue_id in frame.dialogue_ids or []:
        if dialogue_id and dialogue_id not in seen_dialogue_ids:
            dialogue_ids_for_frame.append(dialogue_id)
            seen_dialogue_ids.add(dialogue_id)
    for dialogue_id in indexes["dialogue_ids_by_frame"].get(frame_id, []):
        if dialogue_id and dialogue_id not in seen_dialogue_ids:
            dialogue_ids_for_frame.append(dialogue_id)
            seen_dialogue_ids.add(dialogue_id)
    for dialogue_id in dialogue_ids_for_frame:
        payload = records_by_dialogue_id.get(dialogue_id)
        if not payload:
            continue
        merged = dict(dialogue_by_id.get(dialogue_id) or {})
        merged.update({
            key: value
            for key, value in payload.items()
            if value not in (None, "", [])
        })
        dialogue_by_id[dialogue_id] = merged

    # Split multi-frame dialogue so each frame gets a unique word chunk
    for did, ddict in dialogue_by_id.items():
        frame_segments = ddict.get("frame_segments") or []
        segment_text = next(
            (
                str(segment.get("text") or "").strip()
                for segment in frame_segments
                if str(segment.get("frame_id") or "").strip() == frame_id
            ),
            "",
        )
        if segment_text:
            for text_key in ("raw_line", "line"):
                if ddict.get(text_key):
                    ddict[text_key] = segment_text
            continue
        start_f = ddict.get("start_frame", "")
        end_f = ddict.get("end_frame", "")
        if start_f and end_f and start_f != end_f:
            span_frames = _frame_span_ids_from_index(graph, start_f, end_f, indexes["frame_order_index"])
            if len(span_frames) > 1 and frame_id in span_frames:
                frame_idx = span_frames.index(frame_id)
                for text_key in ("raw_line", "line"):
                    full_text = ddict.get(text_key, "")
                    if full_text:
                        ddict[text_key] = _split_text_chunk(
                            full_text, frame_idx, len(span_frames)
                        )

    # Sort by dialogue order
    dialogue_nodes = sorted(
        dialogue_by_id.values(),
        key=lambda d: d.get("order", 0),
    )

    # Adjacent frames
    prev_frame = graph.frames.get(frame.previous_frame_id) if frame.previous_frame_id else None
    next_frame = graph.frames.get(frame.next_frame_id) if frame.next_frame_id else None

    return {
        "frame": frame.model_dump(),
        "scene": scene.model_dump() if scene else None,
        "cast": cast_nodes,
        "cast_states": cast_states,
        "location": loc_node.model_dump() if loc_node else None,
        "location_state": loc_state if loc_state else None,
        "props": prop_nodes,
        "prop_states": prop_states,
        "dialogue": dialogue_nodes,
        "adjacent_frames": {
            "previous": prev_frame.model_dump() if prev_frame else None,
            "next": next_frame.model_dump() if next_frame else None,
        },
        "world": graph.world.model_dump(),
        "visual": graph.visual.model_dump(),
    }


def _frame_shot_description_text(frame: FrameNode) -> str:
    """Return the canonical shot prose, with legacy fields as load fallback."""
    primary = str(getattr(frame, "shot_description", "") or "").strip()
    if primary:
        return primary

    composition = getattr(frame, "composition", None)
    directing = getattr(frame, "directing", None)
    parts = [
        getattr(composition, "shot", "") if composition is not None else "",
        f"{getattr(composition, 'angle', '')} angle" if composition is not None and getattr(composition, "angle", "") else "",
        getattr(composition, "movement", "") if composition is not None else "",
        f"focus on {getattr(composition, 'focus', '')}" if composition is not None and getattr(composition, "focus", "") else "",
        f"placement {getattr(composition, 'placement', '')}" if composition is not None and getattr(composition, "placement", "") else "",
        f"grouping {getattr(composition, 'grouping', '')}" if composition is not None and getattr(composition, "grouping", "") else "",
        f"rule {getattr(composition, 'rule', '')}" if composition is not None and getattr(composition, "rule", "") else "",
        getattr(directing, "dramatic_purpose", "") if directing is not None else "",
        getattr(directing, "beat_turn", "") if directing is not None else "",
        f"POV owner: {getattr(directing, 'pov_owner', '')}" if directing is not None and getattr(directing, "pov_owner", "") else "",
        f"Viewer learns: {getattr(directing, 'viewer_knowledge_delta', '')}" if directing is not None and getattr(directing, "viewer_knowledge_delta", "") else "",
        f"Power dynamic: {getattr(directing, 'power_dynamic', '')}" if directing is not None and getattr(directing, "power_dynamic", "") else "",
        f"Tension source: {getattr(directing, 'tension_source', '')}" if directing is not None and getattr(directing, "tension_source", "") else "",
        f"Camera motivation: {getattr(directing, 'camera_motivation', '')}" if directing is not None and getattr(directing, "camera_motivation", "") else "",
        f"Movement motivation: {getattr(directing, 'movement_motivation', '')}" if directing is not None and getattr(directing, "movement_motivation", "") else "",
        f"Movement path: {getattr(directing, 'movement_path', '')}" if directing is not None and getattr(directing, "movement_path", "") else "",
        f"Reaction target: {getattr(directing, 'reaction_target', '')}" if directing is not None and getattr(directing, "reaction_target", "") else "",
        f"Transition in: {getattr(composition, 'transition', '')}" if composition is not None and getattr(composition, "transition", "") else "",
    ]
    return " | ".join(_dedupe_preserve_order([str(part).strip() for part in parts if str(part).strip()]))


def build_shot_packet(graph: NarrativeGraph, frame_id: str) -> FramePromptPacket:
    """Build the canonical deterministic shot packet for a frame.

    The packet consolidates neighboring beats, continuity deltas, invariants,
    blocking, background, shot intent, and native-audio context into one
    structured object for downstream prompt assembly.
    """
    ctx = get_frame_context(graph, frame_id)
    frame = graph.frames.get(frame_id)
    if frame is None:
        raise KeyError(f"Frame {frame_id} not found in graph")
    frame_prompt_node = (
        getattr(graph, "frame_prompt_nodes", {}).get(frame_id)
        if getattr(graph, "frame_prompt_nodes", None)
        else None
    )

    prev_frame = graph.frames.get(frame.previous_frame_id) if frame.previous_frame_id else None
    next_frame = graph.frames.get(frame.next_frame_id) if frame.next_frame_id else None
    cast_states = get_frame_cast_records(graph, frame_id)
    visible_cast_states = [
        state for state in cast_states
        if getattr(getattr(state, "frame_role", None), "value", getattr(state, "frame_role", None)) != "referenced"
    ]
    prop_states = get_frame_prop_records(graph, frame_id)
    location_state = get_frame_location_state(graph, frame_id)
    audio = _build_audio_beat(ctx)
    if not audio.turns and getattr(frame, "dialogue", None):
        audio = _build_audio_from_frame_dialogue(frame)

    inferred_visible_cast_ids = _infer_visible_cast_ids(
        graph,
        frame=frame,
        prev_frame=prev_frame,
        next_frame=next_frame,
        ctx=ctx,
        audio=audio,
        visible_cast_states=visible_cast_states,
    )

    prompt_visible_cast_ids = _dedupe_preserve_order(
        list(getattr(frame_prompt_node, "visible_cast_ids", []) or [])
        + list(getattr(frame, "cast_ids", []) or [])
        + [item.cast_id for item in getattr(frame, "cast_visible", []) or [] if getattr(item, "cast_id", "")]
    )
    prompt_visible_prop_ids = _dedupe_preserve_order(
        list(getattr(frame_prompt_node, "visible_prop_ids", []) or [])
        + list(getattr(frame, "prop_ids", []) or [])
        + [item.prop_id for item in getattr(frame, "prop_visible", []) or [] if getattr(item, "prop_id", "")]
    )

    if prompt_visible_cast_ids:
        subject_count = len(prompt_visible_cast_ids)
    else:
        subject_count = _resolve_subject_count(
            frame=frame,
            ctx=ctx,
            audio=audio,
            visible_cast_states=visible_cast_states,
            inferred_visible_cast_ids=inferred_visible_cast_ids,
        )

    explicit_visible_cast_ids = [state.cast_id for state in visible_cast_states]
    if prompt_visible_cast_ids:
        visible_cast_ids = prompt_visible_cast_ids
    elif explicit_visible_cast_ids:
        if (
            inferred_visible_cast_ids
            and subject_count < len(explicit_visible_cast_ids)
            and len(inferred_visible_cast_ids) == subject_count
        ):
            visible_cast_ids = inferred_visible_cast_ids
        elif (
            len(inferred_visible_cast_ids) > len(explicit_visible_cast_ids)
            and subject_count >= len(inferred_visible_cast_ids)
        ):
            visible_cast_ids = inferred_visible_cast_ids
        else:
            visible_cast_ids = explicit_visible_cast_ids
    else:
        visible_cast_ids = inferred_visible_cast_ids
    visible_prop_ids = prompt_visible_prop_ids or [state.prop_id for state in prop_states]

    continuity_deltas = _build_continuity_deltas(graph, frame, prev_frame, visible_cast_states, prop_states, location_state)
    cast_invariants = _dedupe_preserve_order(
        _build_prompt_cast_invariants(graph, visible_cast_ids)
        + _build_cast_invariants(graph, visible_cast_states)
    )
    prop_invariants = _dedupe_preserve_order(
        _build_prompt_prop_invariants(graph, visible_prop_ids)
        + _build_prop_invariants(graph, prop_states)
    )
    location_invariants = _dedupe_preserve_order(
        _build_prompt_location_invariants(graph, getattr(frame, "location_id", "") or "")
        + _build_location_invariants(graph, frame, ctx, location_state)
    )
    blocking = _dedupe_preserve_order(
        _build_frame_visible_blocking(graph, frame)
        + _build_blocking_lines(graph, ctx, visible_cast_states, prop_states=prop_states)
    )
    background = _build_background_lines(frame, ctx)

    # Prepend any user/LLM-authored composition.blocking text as the first
    # BLOCKING line. This was previously written to the graph and round-
    # tripped through the manifest but silently dropped at prompt assembly,
    # so operator edits in the "Blocking" textarea never reached the image
    # or video generator. Tagging it as "Authored stage direction" makes
    # the provenance explicit in the prompt.
    authored_blocking = _compose_authored_blocking_line(frame.composition)
    if authored_blocking:
        blocking = [authored_blocking, *blocking]

    return FramePromptPacket(
        frame_id=frame.frame_id,
        beat_id=frame.beat_id,
        sequence_index=frame.sequence_index,
        location_id=frame.location_id,
        subject_count=subject_count,
        visible_cast_ids=visible_cast_ids,
        visible_prop_ids=visible_prop_ids,
        previous_beat=_neighbor_beat(prev_frame),
        current_beat=getattr(frame_prompt_node, "prompt_text", "") or frame.shot_description or frame.narrative_beat or frame.action_summary or frame.source_text,
        video_optimized_prompt_block=frame.video_optimized_prompt_block or getattr(frame_prompt_node, "prompt_text", ""),
        next_beat=_neighbor_beat(next_frame),
        continuity_deltas=continuity_deltas,
        cast_invariants=cast_invariants,
        prop_invariants=prop_invariants,
        location_invariants=location_invariants,
        blocking=blocking,
        background=background,
        shot_description=_frame_shot_description_text(frame),
        audio=audio,
    )


def _frame_subject_text(frame: FrameNode, ctx: dict[str, Any], audio: FrameAudioBeat) -> str:
    parts = [
        frame.narrative_beat,
        frame.action_summary,
        frame.source_text,
    ]
    for turn in audio.turns:
        parts.extend([
            turn.speaker,
            turn.line,
            turn.performance_direction,
        ])
    return " ".join(part for part in parts if isinstance(part, str) and part).lower()


def _parse_textual_count(text: str) -> int:
    match = _GROUP_OF_RE.search(text or "")
    if not match:
        return 0
    token = match.group(1).lower()
    if token.isdigit():
        return int(token)
    return _NUMBER_WORDS.get(token, 0)


def _looks_collective_visible_beat(text: str) -> bool:
    lowered = (text or "").lower()
    return any(token in lowered for token in _COLLECTIVE_VISIBLE_TOKENS) or bool(_GROUP_OF_RE.search(lowered))


def _visible_cast_ids_for_frame(graph: NarrativeGraph, frame_id: str | None) -> list[str]:
    if not frame_id:
        return []
    return [
        state.cast_id
        for state in get_frame_cast_records(graph, frame_id)
        if getattr(getattr(state, "frame_role", None), "value", getattr(state, "frame_role", None)) != "referenced"
    ]


def _dedupe_preserve_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        if not value or value in seen:
            continue
        seen.add(value)
        ordered.append(value)
    return ordered


def _build_audio_from_frame_dialogue(frame: FrameNode) -> FrameAudioBeat:
    turns: list[FrameAudioTurn] = []
    environment = getattr(frame, "dialogue_environment", None)
    for index, turn in enumerate(getattr(frame, "dialogue", []) or [], start=1):
        text = str(getattr(turn, "text", "") or "").strip()
        cast_id = str(getattr(turn, "cast_id", "") or "").strip()
        speaker = str(getattr(turn, "speaker_tag", "") or cast_id).strip()
        if not text and not cast_id:
            continue
        turns.append(
            FrameAudioTurn(
                dialogue_id=str(getattr(turn, "text_coordinate", "") or f"{frame.frame_id}_dialogue_{index:02d}"),
                cast_id=cast_id,
                speaker=speaker,
                line=text,
                performance_direction=str(getattr(turn, "tone_delivery", "") or "").strip(),
                env_intensity=getattr(environment, "intensity", None) if environment is not None else None,
                env_medium=getattr(environment, "medium", None) if environment is not None else None,
                env_atmosphere=list(getattr(environment, "atmosphere", []) or []) if environment is not None else [],
            )
        )
    return FrameAudioBeat(
        dialogue_present=bool(turns),
        turns=turns,
    )


def _build_prompt_cast_invariants(graph: NarrativeGraph, cast_ids: list[str]) -> list[str]:
    """Return prompt-safe cast identity anchors for frame generation.

    Frame image prompts should not restate cast appearance, wardrobe, or
    prompt-node prose. Those visual details belong in the cast reference
    images. Per-frame pose/action details come from FrameNode.cast_visible
    and blocking state, not from the base CastNode description.
    """
    invariants: list[str] = []
    for cast_id in cast_ids:
        cast = graph.cast.get(cast_id)
        display_name = str(getattr(cast, "name", "") or cast_id).strip() if cast is not None else cast_id
        bits = [display_name, f"cast_id {cast_id}"]
        text = " | ".join(str(bit).strip() for bit in bits if str(bit).strip())
        if text:
            invariants.append(text)
    return invariants


def _build_prompt_prop_invariants(graph: NarrativeGraph, prop_ids: list[str]) -> list[str]:
    invariants: list[str] = []
    prompt_nodes = getattr(graph, "prop_prompt_nodes", {}) or {}
    for prop_id in prop_ids:
        prompt_node = prompt_nodes.get(prop_id)
        text = str(getattr(prompt_node, "prompt_text", "") or "").strip() if prompt_node is not None else ""
        if text:
            invariants.append(text)
            continue
        prop = graph.props.get(prop_id)
        if prop is not None:
            text = " | ".join(
                part
                for part in [prop.name, prop.description, prop.appearance, prop.use]
                if str(part).strip()
            )
            if text:
                invariants.append(text)
    return invariants


def _build_prompt_location_invariants(graph: NarrativeGraph, location_id: str) -> list[str]:
    if not location_id:
        return []
    prompt_node = (getattr(graph, "location_prompt_nodes", {}) or {}).get(location_id)
    if prompt_node is not None and getattr(prompt_node, "prompt_text", ""):
        return [str(getattr(prompt_node, "prompt_text", "")).strip()]
    location = graph.locations.get(location_id)
    if location is None:
        location = (getattr(graph, "sublocations", {}) or {}).get(location_id)
    if location is None:
        return []
    text = " | ".join(
        str(part).strip()
        for part in [
            getattr(location, "name", ""),
            getattr(location, "description", ""),
            getattr(location, "size", ""),
            getattr(location, "structures", ""),
            getattr(location, "appearance", ""),
            getattr(location, "northfacing", ""),
            getattr(location, "southfacing", ""),
            getattr(location, "eastfacing", ""),
            getattr(location, "westfacing", ""),
            getattr(location, "exterior_view", ""),
        ]
        if str(part).strip()
    )
    return [text] if text else []


def _build_frame_visible_blocking(graph: NarrativeGraph, frame: FrameNode) -> list[str]:
    lines: list[str] = []
    cast_lookup = {cast.cast_id: cast.name for cast in graph.cast.values()}
    prop_lookup = {prop.prop_id: prop.name for prop in graph.props.values()}

    for item in getattr(frame, "cast_visible", []) or []:
        cast_id = str(getattr(item, "cast_id", "") or "").strip()
        if not cast_id:
            continue
        bits = [
            cast_lookup.get(cast_id, cast_id),
            f"cast_id {cast_id}",
            f"at {getattr(item, 'position', '')}" if getattr(item, "position", "") else "",
            f"depth {getattr(item, 'depth', '')}" if getattr(item, "depth", "") else "",
            f"head_facing {getattr(item, 'head_facing', '')}" if getattr(item, "head_facing", "") else "",
            f"body_facing {getattr(item, 'body_facing', '')}" if getattr(item, "body_facing", "") else "",
            f"state {getattr(item, 'state', '')}" if getattr(item, "state", "") else "",
            f"interaction_document {getattr(item, 'interaction_document', '')}" if getattr(item, "interaction_document", "") else "",
        ]
        line = " | ".join(str(bit).strip() for bit in bits if str(bit).strip())
        if line:
            lines.append(line)

    for item in getattr(frame, "prop_visible", []) or []:
        prop_id = str(getattr(item, "prop_id", "") or "").strip()
        if not prop_id:
            continue
        holder = str(getattr(item, "holder_cast_id", "") or "").strip()
        bits = [
            prop_lookup.get(prop_id, prop_id),
            f"held by {cast_lookup.get(holder, holder)}" if holder and holder != "none" else "",
            getattr(item, "condition_or_action", ""),
        ]
        line = " | ".join(str(bit).strip() for bit in bits if str(bit).strip())
        if line:
            lines.append(line)
    return lines


def _shot_implied_subject_count(frame: FrameNode) -> int:
    shot = _frame_shot_description_text(frame).lower()
    if "two_shot" in shot or "two shot" in shot:
        return 2
    if "three_shot" in shot or "three shot" in shot:
        return 3
    return 0


def _primary_visual_dialogue_cast_ids(
    graph: NarrativeGraph,
    frame_id: str,
    audio: FrameAudioBeat,
) -> list[str]:
    cast_ids: list[str] = []
    records_by_id = dialogue_records_by_id(graph)
    for turn in audio.turns:
        dialogue = records_by_id.get(turn.dialogue_id)
        if dialogue is not None:
            if dialogue.get("primary_visual_frame") != frame_id:
                continue
            cast_id = str(dialogue.get("cast_id") or "").strip()
            if cast_id:
                cast_ids.append(cast_id)
            continue
        if turn.cast_id:
            cast_ids.append(turn.cast_id)
    return _dedupe_preserve_order(cast_ids)


def _mentioned_cast_ids(graph: NarrativeGraph, text: str) -> list[str]:
    lowered = (text or "").lower()
    mentions: list[tuple[int, str]] = []
    for cast_id, cast_node in graph.cast.items():
        candidates: list[str] = []
        for raw in (
            getattr(cast_node, "display_name", None),
            getattr(cast_node, "name", None),
            getattr(cast_node, "source_name", None),
        ):
            cleaned = re.sub(r"\s+", " ", (raw or "").strip()).lower()
            if not cleaned:
                continue
            candidates.append(cleaned)
            first = cleaned.split()[0]
            if len(first) >= 4:
                candidates.append(first)

        first_index: int | None = None
        for token in candidates:
            match = re.search(rf"(?<!\w){re.escape(token)}(?!\w)", lowered)
            if not match:
                continue
            if first_index is None or match.start() < first_index:
                first_index = match.start()
        if first_index is not None:
            mentions.append((first_index, cast_id))

    mentions.sort(key=lambda item: item[0])
    return _dedupe_preserve_order([cast_id for _, cast_id in mentions])


def _looks_screen_mediated_human_beat(text: str, audio: FrameAudioBeat) -> bool:
    has_screen_context = any(token in text for token in _SCREEN_CONTEXT_TOKENS)
    has_human_signal = audio.dialogue_present or any(token in text for token in _SCREEN_HUMAN_TOKENS)
    return has_screen_context and has_human_signal


def _looks_single_subject_visible_beat(frame: FrameNode, text: str) -> bool:
    cinematic = " ".join(
        part.strip().lower()
        for part in (
            getattr(getattr(frame, "cinematic_tag", None), "ai_prompt_language", ""),
            getattr(getattr(frame, "cinematic_tag", None), "definition", ""),
        )
        if isinstance(part, str) and part.strip()
    )
    combined = f"{text}\n{cinematic}".lower()
    return any(token in combined for token in _SINGLE_SUBJECT_VISIBLE_TOKENS)


def _infer_visible_cast_ids(
    graph: NarrativeGraph,
    *,
    frame: FrameNode,
    prev_frame: FrameNode | None,
    next_frame: FrameNode | None,
    ctx: dict[str, Any],
    audio: FrameAudioBeat,
    visible_cast_states: list[FrameCastVisible],
) -> list[str]:
    explicit_ids = [state.cast_id for state in visible_cast_states]

    text = _frame_subject_text(frame, ctx, audio)
    shot_implied_count = _shot_implied_subject_count(frame)
    primary_dialogue_ids = _primary_visual_dialogue_cast_ids(graph, frame.frame_id, audio)
    named_cast_ids = _mentioned_cast_ids(graph, text)
    single_subject_focus = _looks_single_subject_visible_beat(frame, text)
    if explicit_ids:
        if single_subject_focus:
            narrowed = _dedupe_preserve_order(primary_dialogue_ids + named_cast_ids + explicit_ids)
            return narrowed[:1] if narrowed else explicit_ids[:1]
        expanded_ids = _dedupe_preserve_order(explicit_ids + primary_dialogue_ids + named_cast_ids)
        if (
            len(explicit_ids) == 1
            and len(expanded_ids) > 1
            and (
                _looks_collective_visible_beat(text)
                or shot_implied_count >= 2
                or _parse_textual_count(text) >= 2
            )
        ):
            if shot_implied_count >= 2:
                return expanded_ids[: max(shot_implied_count, len(expanded_ids))]
            return expanded_ids
        return explicit_ids

    prev_ids = _visible_cast_ids_for_frame(graph, getattr(prev_frame, "frame_id", None))
    next_ids = _visible_cast_ids_for_frame(graph, getattr(next_frame, "frame_id", None))
    if _looks_collective_visible_beat(text):
        collective_ids = _dedupe_preserve_order(list(chain(prev_ids, next_ids)))
        if len(collective_ids) >= 2:
            return collective_ids

    inferred_named_ids = _dedupe_preserve_order(primary_dialogue_ids + named_cast_ids)
    if inferred_named_ids:
        if single_subject_focus:
            return inferred_named_ids[:1]
        if shot_implied_count >= 2:
            return inferred_named_ids[:shot_implied_count]
        if _looks_collective_visible_beat(text) or len(inferred_named_ids) >= 2:
            return inferred_named_ids
        if primary_dialogue_ids:
            return inferred_named_ids[: max(len(primary_dialogue_ids), 1)]
        if len(inferred_named_ids) == 1:
            return inferred_named_ids

    if not _looks_screen_mediated_human_beat(text, audio):
        return []

    dialogue_ids = _dedupe_preserve_order([
        turn.cast_id for turn in audio.turns if getattr(turn, "cast_id", None)
    ])
    if dialogue_ids:
        return dialogue_ids

    shared = [cast_id for cast_id in prev_ids if cast_id in next_ids]
    if shared:
        return _dedupe_preserve_order(shared)
    if len(prev_ids) == 1:
        return prev_ids
    if len(next_ids) == 1:
        return next_ids
    return _dedupe_preserve_order(list(chain(prev_ids, next_ids)))[:1]


def _resolve_subject_count(
    *,
    frame: FrameNode,
    ctx: dict[str, Any],
    audio: FrameAudioBeat,
    visible_cast_states: list[FrameCastVisible],
    inferred_visible_cast_ids: list[str],
) -> int:
    explicit_count = len(visible_cast_states)
    text = _frame_subject_text(frame, ctx, audio)
    shot_implied_count = _shot_implied_subject_count(frame)
    textual_count = _parse_textual_count(text)
    if _looks_single_subject_visible_beat(frame, text):
        return 1
    if explicit_count:
        if (
            len(inferred_visible_cast_ids) > explicit_count
            and (
                _looks_collective_visible_beat(text)
                or shot_implied_count >= 2
                or textual_count >= 2
            )
        ):
            return len(inferred_visible_cast_ids)
        return explicit_count

    if inferred_visible_cast_ids:
        return len(inferred_visible_cast_ids)

    if textual_count:
        return textual_count
    if shot_implied_count:
        return shot_implied_count
    if _looks_collective_visible_beat(text):
        return 2
    if any(token in text for token in _HAND_ACTION_TOKENS):
        return 1
    return 0


def _neighbor_beat(frame: Optional[FrameNode]) -> Optional[FrameNeighborBeat]:
    if frame is None:
        return None
    return FrameNeighborBeat(
        frame_id=frame.frame_id,
        narrative_beat=frame.narrative_beat,
        action_summary=frame.action_summary,
        beat_id=frame.beat_id,
        is_dialogue=frame.is_dialogue,
    )


def _build_continuity_deltas(
    graph: NarrativeGraph,
    frame: FrameNode,
    prev_frame: Optional[FrameNode],
    cast_states: list[FrameCastVisible],
    prop_states: list[FramePropVisible],
    location_state: Optional[dict[str, Any]],
) -> list[str]:
    if prev_frame is None:
        return ["Sequence opener."]

    deltas: list[str] = []

    prev_cast = {
        state.cast_id: state
        for state in get_frame_cast_records(graph, prev_frame.frame_id)
        if getattr(getattr(state, "frame_role", None), "value", getattr(state, "frame_role", None)) != "referenced"
    }
    current_cast = {state.cast_id: state for state in cast_states}

    prev_ids = set(prev_cast)
    current_ids = set(current_cast)
    added = sorted(current_ids - prev_ids)
    removed = sorted(prev_ids - current_ids)
    if added:
        deltas.append("Cast entering frame: " + ", ".join(added))
    if removed:
        deltas.append("Cast leaving frame: " + ", ".join(removed))

    for cast_id in sorted(prev_ids & current_ids):
        prev_state = prev_cast[cast_id]
        curr_state = current_cast[cast_id]
        changed: list[str] = []
        for field_name in (
            "action",
            "posture",
            "emotion",
            "movement",
            "acting_cue",
            "voice_quality",
            "screen_position",
            "facing_direction",
            "looking_at",
            "eye_direction",
            "injury",
            "active_state_tag",
        ):
            prev_value = getattr(prev_state, field_name, None)
            curr_value = getattr(curr_state, field_name, None)
            if prev_value != curr_value and curr_value not in (None, "", []):
                changed.append(f"{field_name}={curr_value}")
        if prev_state.props_held != curr_state.props_held and curr_state.props_held:
            changed.append("props_held=" + ",".join(curr_state.props_held))
        if changed:
            deltas.append(f"{cast_id}: " + "; ".join(changed))

    prev_props = {
        state.prop_id: state
        for state in get_frame_prop_records(graph, prev_frame.frame_id)
    }
    current_props = {state.prop_id: state for state in prop_states}
    for prop_id in sorted(set(prev_props) | set(current_props)):
        prev_state = prev_props.get(prop_id)
        curr_state = current_props.get(prop_id)
        if prev_state is None and curr_state is not None:
            deltas.append(f"{prop_id}: enters frame {curr_state.condition}")
            continue
        if prev_state is not None and curr_state is None:
            deltas.append(f"{prop_id}: leaves frame")
            continue
        if prev_state and curr_state:
            prop_changes: list[str] = []
            if prev_state.condition != curr_state.condition:
                prop_changes.append(f"condition={curr_state.condition}")
            if prev_state.holder_cast_id != curr_state.holder_cast_id and curr_state.holder_cast_id:
                prop_changes.append(f"holder={curr_state.holder_cast_id}")
            if prev_state.visibility != curr_state.visibility:
                prop_changes.append(f"visibility={curr_state.visibility}")
            if prop_changes:
                deltas.append(f"{prop_id}: " + "; ".join(prop_changes))

    prev_location_state = get_frame_location_state(graph, prev_frame.frame_id)
    if prev_frame.location_id != frame.location_id and frame.location_id:
        deltas.append(f"Location shifts to {frame.location_id}")
    if location_state and (
        prev_location_state is None
        or prev_location_state.condition_modifiers != location_state.condition_modifiers
        or prev_location_state.atmosphere_override != location_state.atmosphere_override
        or prev_location_state.lighting_override != location_state.lighting_override
    ):
        loc_bits: list[str] = []
        if location_state.condition_modifiers:
            loc_bits.append("condition=" + ", ".join(location_state.condition_modifiers))
        if location_state.atmosphere_override:
            loc_bits.append(f"atmosphere={location_state.atmosphere_override}")
        if location_state.lighting_override:
            loc_bits.append(f"lighting={location_state.lighting_override}")
        if loc_bits:
            deltas.append("Location state: " + "; ".join(loc_bits))

    if not deltas:
        deltas.append("Maintain prior frame continuity with no major state changes.")
    return deltas


def _build_cast_invariants(graph: NarrativeGraph, cast_states: list[FrameCastVisible]) -> list[str]:
    """Return identity-only cast anchors for frame/video prompt packets.

    Appearance and wardrobe are locked by reference images. Frame-specific
    direction is supplied by FrameNode.cast_visible and FrameCastVisible blocking
    lines. Keeping cast_invariants identity-only prevents base character prose
    from leaking into generated frame prompts.
    """
    invariants: list[str] = []
    for state in cast_states:
        cast = graph.cast.get(state.cast_id)
        display_name = str(getattr(cast, "name", "") or state.cast_id).strip() if cast is not None else state.cast_id
        invariants.append(" | ".join(bit for bit in [display_name, f"cast_id {state.cast_id}"] if bit))
    return invariants


def _build_prop_invariants(graph: NarrativeGraph, prop_states: list[FramePropVisible]) -> list[str]:
    invariants: list[str] = []
    for state in prop_states:
        prop = graph.props.get(state.prop_id)
        name = prop.name if prop else state.prop_id
        bits = [name, f"condition {state.condition}", f"visibility {state.visibility}"]
        if state.holder_cast_id:
            bits.append(f"held by {state.holder_cast_id}")
        if state.spatial_position:
            bits.append(state.spatial_position)
        invariants.append(" | ".join(bit for bit in bits if bit))
    return invariants


def _build_location_invariants(
    graph: NarrativeGraph,
    frame: FrameNode,
    ctx: dict,
    location_state: Optional[dict[str, Any]],
) -> list[str]:
    invariants: list[str] = []
    location = None
    if frame.location_id:
        location = graph.locations.get(frame.location_id) or (getattr(graph, "sublocations", {}) or {}).get(frame.location_id)
    if location is not None:
        invariants.append(location.name)
        if location.description:
            invariants.append(location.description)
        for value in (
            location.size,
            location.structures,
            location.appearance,
            location.northfacing,
            location.southfacing,
            location.eastfacing,
            location.westfacing,
            location.exterior_view,
        ):
            if value:
                invariants.append(value)
    if frame.time_of_day:
        time_of_day = getattr(frame.time_of_day, "value", frame.time_of_day)
        invariants.append(f"time_of_day {time_of_day}")

    bg = frame.background
    if bg.camera_facing:
        invariants.append(f"camera_facing {bg.camera_facing}")
    visible_description = bg.visible_description
    if not visible_description and bg.camera_facing and ctx.get("location"):
        direction_attr = {
            "north": "northfacing",
            "south": "southfacing",
            "east": "eastfacing",
            "west": "westfacing",
            "exterior": "exterior_view",
        }.get(str(bg.camera_facing))
        if direction_attr:
            visible_description = str(ctx["location"].get(direction_attr, "") or "")
    if visible_description:
        invariants.append(visible_description)

    lighting = frame.environment.lighting
    if lighting.direction or lighting.quality or lighting.color_temp:
        lighting_bits = [
            getattr(lighting.direction, "value", lighting.direction) or "",
            getattr(lighting.quality, "value", lighting.quality) or "",
            lighting.color_temp or "",
            lighting.motivated_source or "",
        ]
        invariants.append("lighting " + ", ".join(bit for bit in lighting_bits if bit))

    atmosphere = frame.environment.atmosphere
    atmosphere_bits = [
        atmosphere.weather or "",
        atmosphere.particles or "",
        atmosphere.ambient_motion or "",
        atmosphere.temperature_feel or "",
    ]
    if any(atmosphere_bits):
        invariants.append("atmosphere " + ", ".join(bit for bit in atmosphere_bits if bit))

    if location_state:
        if location_state.condition_modifiers:
            invariants.append("location modifiers " + ", ".join(location_state.condition_modifiers))
        if location_state.atmosphere_override:
            invariants.append("location atmosphere " + location_state.atmosphere_override)
        if location_state.lighting_override:
            invariants.append("location lighting " + location_state.lighting_override)

    return invariants


def _compose_authored_blocking_line(composition: "FrameComposition") -> str:
    """Return a single-line BLOCKING entry for any author-supplied stage
    direction captured on FrameComposition.

    Only the free-text `blocking` field is surfaced here because it has
    no other path into the prompt. The structured composition fields are
    already folded into the frame shot description, so emitting them here
    too would double-count them in the final prompt.
    """
    blocking = (getattr(composition, "blocking", None) or "").strip()
    if not blocking:
        return ""
    return f"Authored stage direction: {blocking}"


def _build_blocking_lines(
    graph: NarrativeGraph,
    ctx: dict,
    cast_states: list[FrameCastVisible],
    prop_states: Optional[list["FramePropVisible"]] = None,
) -> list[str]:
    blocking: list[str] = []
    cast_lookup = {cast.cast_id: cast.name for cast in graph.cast.values()}
    prop_lookup = {prop.prop_id: prop.name for prop in graph.props.values()}

    # Collect every (cast_id, prop_id, verb) already emitted from the
    # cast-side blocking line so the reciprocal prop-side line does not
    # re-state the same fact. The graph deliberately mirrors
    # FrameCastVisible.prop_relations <-> FramePropVisible.interacting_cast so
    # the prompt builder could read from either direction, but historically
    # we emitted BOTH, giving every action two prompt lines (e.g. "Kael |
    # examining needle" followed by "needle | examined by Kael"). That
    # wastes prompt budget and framing noise. We now treat the cast side
    # as canonical and filter the prop side's interacting_cast entries
    # accordingly.
    cast_emitted_relations: set[tuple[str, str, str]] = set()

    for state in cast_states:
        bits = [cast_lookup.get(state.cast_id, state.cast_id)]
        if state.screen_position:
            bits.append(f"at {state.screen_position}")
        elif state.spatial_position:
            bits.append(f"at {state.spatial_position}")
        if state.facing_direction:
            bits.append(f"facing {state.facing_direction}")
        if state.action:
            bits.append(state.action)
        elif state.posture:
            posture = getattr(state.posture, "value", state.posture)
            bits.append(str(posture))
        if state.movement:
            bits.append(f"movement {state.movement}")
        if state.acting_cue:
            bits.append(f"acting {state.acting_cue}")
        if state.voice_quality and state.voice_quality != "silent":
            bits.append(f"voice {state.voice_quality}")
        if state.looking_at:
            # Resolve prop_id or cast_id references so the prompt reads
            # "looking at Kael" / "looking at needle" rather than the
            # raw graph id.
            target = state.looking_at
            resolved = cast_lookup.get(target) or prop_lookup.get(target)
            bits.append(f"looking at {resolved or target}")
        if state.eye_direction and state.eye_direction != "forward":
            bits.append(f"eyes {state.eye_direction}")

        # Prop relations — prefer the structured prop_relations map
        # (cast_state.prop_relations[prop_id] = PropRelation verb) over
        # the flat props_held list because the verb tells the image
        # model what the cast is DOING with the prop (holding vs
        # leaning_against vs examining). Falls back to props_held for
        # older graphs authored before the enricher emitted the map.
        relation_phrases: list[str] = []
        seen_prop_ids: set[str] = set()
        if state.prop_relations:
            # Emit up to 3 relations, grouped by verb, so "holding needle,
            # pincers | leaning on workbench" reads tightly.
            grouped: dict[str, list[str]] = {}
            for prop_id, verb in state.prop_relations.items():
                seen_prop_ids.add(prop_id)
                verb_norm = (verb or "").strip().lower().replace("_", " ")
                name = prop_lookup.get(prop_id, prop_id)
                grouped.setdefault(verb_norm, []).append(name)
                # Record the canonical active fact so the prop-side loop
                # can skip emitting the reciprocal passive form.
                if verb_norm:
                    cast_emitted_relations.add((state.cast_id, prop_id, verb_norm))
            for verb_norm, names in grouped.items():
                if not verb_norm:
                    continue
                relation_phrases.append(f"{verb_norm} {', '.join(names[:3])}")
                if len(relation_phrases) >= 3:
                    break
        # Back-fill from props_held for anything the map didn't cover —
        # keeps legacy data visible.
        legacy_held = [
            prop_lookup.get(pid, pid)
            for pid in (state.props_held or [])
            if pid not in seen_prop_ids
        ]
        if legacy_held:
            relation_phrases.append("holding " + ", ".join(legacy_held[:3]))
            # legacy_held synthesises a "holding" relation — mirror it
            # into the emitted-relations set so the prop-anchored loop
            # does not re-state "held by …".
            for pid in (state.props_held or []):
                if pid in seen_prop_ids:
                    continue
                cast_emitted_relations.add((state.cast_id, pid, "holding"))
        for phrase in relation_phrases:
            bits.append(phrase)

        blocking.append(" | ".join(bit for bit in bits if bit))

    # Append per-prop blocking lines so the image model knows where
    # props sit in the frame even when no cast is gripping them — e.g.,
    # "workbench | at frame_center | held by Lyra, looked at by Kael".
    # Caller passes prop_states when available (build_shot_packet has
    # already fetched them); fall back to ctx so legacy callers still
    # get a useful render.
    if prop_states is None:
        ctx_frame = ctx.get("frame", {}) if isinstance(ctx, dict) else {}
        frame_id = ctx_frame.get("frame_id") or ""
        prop_states = (
            get_frame_prop_records(graph, frame_id) if frame_id else []
        )
    for ps in prop_states:
        name = prop_lookup.get(ps.prop_id, ps.prop_id)
        prop_bits = [name]
        if ps.screen_position:
            prop_bits.append(f"at {ps.screen_position}")
        elif ps.spatial_position:
            prop_bits.append(f"at {ps.spatial_position}")
        if ps.size_hint:
            prop_bits.append(f"{ps.size_hint}")
        if ps.visibility and ps.visibility != "visible":
            prop_bits.append(ps.visibility.replace("_", " "))
        if ps.interacting_cast:
            # Render interactions grouped by verb so repeated verbs
            # ("looked at by Lyra, Kael") don't duplicate. We also filter
            # out any (cast, prop, verb) triples already stated on the
            # cast side so the prompt does not carry both "Kael |
            # examining needle" and "needle | examined by Kael".
            grouped: dict[str, list[str]] = {}
            for cast_id, verb in ps.interacting_cast.items():
                verb_norm = (verb or "").strip().lower().replace("_", " ")
                if (cast_id, ps.prop_id, verb_norm) in cast_emitted_relations:
                    continue
                cast_name = cast_lookup.get(cast_id, cast_id)
                grouped.setdefault(verb_norm, []).append(cast_name)
            for verb_norm, names in grouped.items():
                if not verb_norm:
                    continue
                # Transform active verb ("holding") into passive
                # description ("held by") for prop-anchored rendering.
                # Falls back to the raw verb when no passive form is
                # known — still readable.
                passive = _PROP_VERB_PASSIVE.get(verb_norm, f"{verb_norm} by")
                prop_bits.append(f"{passive} {', '.join(names[:3])}")
        elif ps.holder_cast_id:
            # Skip the legacy holder_cast_id shorthand if the cast side
            # already emitted the equivalent "holding <prop>" relation.
            if (ps.holder_cast_id, ps.prop_id, "holding") not in cast_emitted_relations:
                holder = cast_lookup.get(ps.holder_cast_id, ps.holder_cast_id)
                prop_bits.append(f"held by {holder}")
        if ps.condition and ps.condition != "intact":
            prop_bits.append(ps.condition)
        # If the only content left after dedup is the prop's own name
        # (all interactions were already emitted on the cast side and
        # there is no spatial/condition payload), suppress the line —
        # repeating "needle" alone is redundant with the cast row that
        # already said "Kael | examining needle".
        if len(prop_bits) <= 1:
            continue
        blocking.append(" | ".join(bit for bit in prop_bits if bit))

    return blocking


# Passive-voice rewrites of PropRelation verbs for prop-anchored
# blocking lines. Example: cast "holding" prop → prop "held by" cast.
# Missing entries default to "<verb> by" which is always grammatical
# even if awkward ("leaning on by Lyra"); the enricher emits the
# canonical snake_case verb and we pick the closest English passive.
_PROP_VERB_PASSIVE: dict[str, str] = {
    "holding": "held by",
    "grasping": "grasped by",
    "carrying": "carried by",
    "lifting": "lifted by",
    "placing": "placed by",
    "dropping": "dropped by",
    "reaching for": "reached for by",
    "touching": "touched by",
    "pointing at": "pointed at by",
    "passing": "passed by",
    "receiving": "received by",
    "sitting on": "sat on by",
    "standing on": "stood on by",
    "stepping on": "stepped on by",
    "kneeling beside": "beside",
    "leaning on": "leaned on by",
    "leaning against": "leaned against by",
    "wearing": "worn by",
    "looking at": "looked at by",
    "examining": "examined by",
    "using": "used by",
    "aiming at": "aimed at by",
    "behind": "in front of",
    "in front of": "behind",
    "near": "near",
    "adjacent to": "adjacent to",
}


def _build_background_lines(frame: FrameNode, ctx: dict) -> list[str]:
    lines: list[str] = []
    if frame.time_of_day:
        time_of_day = getattr(frame.time_of_day, "value", frame.time_of_day)
        lines.append(f"time_of_day {time_of_day}")
    if getattr(frame, "background_visual_description", ""):
        lines.append(frame.background_visual_description)
    if getattr(frame, "sfx_description", ""):
        lines.append(f"sound cue {frame.sfx_description}")
    if getattr(frame, "atmospheric_sound_description", ""):
        lines.append(f"atmosphere {frame.atmospheric_sound_description}")
    if getattr(frame, "lighting", ""):
        lines.append(f"lighting {frame.lighting}")
    bg = frame.background
    if bg.visible_description:
        lines.append(bg.visible_description)
    if bg.background_action:
        lines.append(bg.background_action)
    if bg.background_sound:
        lines.append(f"sound cue {bg.background_sound}")
    if bg.background_music:
        lines.append(f"music cue {bg.background_music}")
    for layer in bg.depth_layers[:3]:
        lines.append(layer)

    env = frame.environment
    if env.foreground_objects:
        lines.append("foreground " + ", ".join(env.foreground_objects[:3]))
    if env.midground_detail:
        lines.append("midground " + env.midground_detail)
    if env.background_depth:
        lines.append("background depth " + env.background_depth)
    return _dedupe_preserve_order(lines)


def _build_audio_beat(ctx: dict) -> FrameAudioBeat:
    dialogue_nodes = ctx.get("dialogue", [])
    turns: list[FrameAudioTurn] = []

    for dnode in dialogue_nodes:
        turns.append(FrameAudioTurn(
            dialogue_id=dnode.get("dialogue_id", ""),
            cast_id=dnode.get("cast_id", ""),
            speaker=dnode.get("speaker", ""),
            line=dnode.get("raw_line", ""),
            performance_direction=dnode.get("performance_direction", ""),
            env_intensity=dnode.get("env_intensity"),
            env_distance=dnode.get("env_distance"),
            env_medium=dnode.get("env_medium"),
            env_atmosphere=dnode.get("env_atmosphere", []) or [],
        ))

    return FrameAudioBeat(
        dialogue_present=bool(turns),
        turns=turns,
    )


def _frame_in_span(
    graph: NarrativeGraph,
    frame_id: str,
    start_frame: str,
    end_frame: str,
) -> bool:
    """Check if a frame falls within a temporal span (inclusive)."""
    if frame_id == start_frame or frame_id == end_frame:
        return True
    try:
        order = graph.frame_order
        fi = order.index(frame_id)
        si = order.index(start_frame)
        ei = order.index(end_frame)
        return si <= fi <= ei
    except ValueError:
        return False


def _get_span_frame_ids(
    graph: NarrativeGraph,
    start_frame: str,
    end_frame: str,
) -> list[str]:
    """Return the ordered list of frame IDs from start_frame to end_frame inclusive."""
    if start_frame == end_frame:
        return [start_frame]
    try:
        order = graph.frame_order
        si = order.index(start_frame)
        ei = order.index(end_frame)
        return order[si:ei + 1]
    except ValueError:
        return [start_frame]


def _split_text_chunk(text: str, chunk_index: int, total_chunks: int) -> str:
    """Split text into total_chunks roughly equal word groups and return chunk_index.

    Splits on sentence boundaries when possible so each frame gets coherent
    phrases rather than mid-sentence cuts.
    """
    import re as _re

    # Try sentence-level split first
    sentences = [s.strip() for s in _re.split(r'(?<=[.!?…])\s+', text) if s.strip()]
    if len(sentences) >= total_chunks:
        # Distribute sentences across chunks
        per_chunk = len(sentences) / total_chunks
        start = round(chunk_index * per_chunk)
        end = round((chunk_index + 1) * per_chunk)
        return " ".join(sentences[start:end])

    # Fall back to word-level split
    words = text.split()
    if not words:
        return ""
    per_chunk = len(words) / total_chunks
    start = round(chunk_index * per_chunk)
    end = round((chunk_index + 1) * per_chunk)
    # Ensure at least one word per chunk
    if start >= len(words):
        return ""
    end = max(end, start + 1)
    return " ".join(words[start:end])


# ═══════════════════════════════════════════════════════════════════════════════
# UPSERT OPERATIONS
# ═══════════════════════════════════════════════════════════════════════════════


def _dialogue_data_value(data: dict[str, Any], *keys: str, default: Any = "") -> Any:
    for key in keys:
        if key in data and data.get(key) is not None:
            return data.get(key)
    return default


def _dialogue_string_list(value: Any) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, (list, tuple, set)):
        return [str(item).strip() for item in value if str(item or "").strip()]
    return [str(value).strip()]


def _dialogue_frame_segment_ids(value: Any) -> list[str]:
    frame_ids: list[str] = []
    for segment in value or []:
        if isinstance(segment, dict):
            frame_id = str(segment.get("frame_id") or "").strip()
        else:
            frame_id = str(getattr(segment, "frame_id", "") or "").strip()
        if frame_id:
            frame_ids.append(frame_id)
    return frame_ids


def _dialogue_turn_matches(frame: FrameNode, turn: Any, index: int, dialogue_id: str) -> bool:
    return frame_dialogue_id(frame, turn, index) == dialogue_id


def _remove_frame_dialogue_turns(frame: FrameNode, dialogue_id: str) -> int:
    records = list(getattr(frame, "dialogue", []) or [])
    kept: list[FrameDialogueTurn] = []
    removed = 0
    for index, turn in enumerate(records, start=1):
        if _dialogue_turn_matches(frame, turn, index, dialogue_id):
            removed += 1
            continue
        kept.append(turn)
    if removed:
        frame.dialogue = kept
    return removed


def _record_frame_field_write(
    frame: FrameNode,
    field_path: str,
    value: Any,
    provenance: Provenance,
    *,
    notes: str = "",
) -> None:
    writer = (
        provenance.last_modified_by
        or provenance.generated_by
        or "graph.api.upsert_node"
    )
    try:
        from graph.field_provenance import record_field_write

        stamped = record_field_write(
            frame,
            field_path,
            value,
            writer=writer,
            source_chunk=provenance.source_prose_chunk,
            confidence=provenance.confidence,
            run_id=provenance.run_id,
            notes=notes or None,
        )
    except Exception:
        stamped = False
    if not stamped:
        setattr(frame, field_path, value)


def _dialogue_target_frame_id(data: dict[str, Any]) -> str:
    return str(
        data.get("primary_visual_frame")
        or data.get("start_frame")
        or data.get("frame_id")
        or ""
    ).strip()


def _dialogue_link_frame_ids(
    graph: NarrativeGraph,
    data: dict[str, Any],
    primary_frame_id: str,
) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()

    def add(frame_id: str) -> None:
        frame_id = str(frame_id or "").strip()
        if frame_id and frame_id in graph.frames and frame_id not in seen:
            ordered.append(frame_id)
            seen.add(frame_id)

    add(primary_frame_id)

    start_frame = str(data.get("start_frame") or primary_frame_id or "").strip()
    end_frame = str(data.get("end_frame") or start_frame or "").strip()
    if start_frame:
        frame_order_index = {frame_id: index for index, frame_id in enumerate(graph.frame_order)}
        for frame_id in _frame_span_ids_from_index(graph, start_frame, end_frame, frame_order_index):
            add(frame_id)

    for frame_id in _dialogue_string_list(data.get("reaction_frame_ids")):
        add(frame_id)
    for frame_id in _dialogue_frame_segment_ids(data.get("frame_segments")):
        add(frame_id)

    return ordered


def _upsert_frame_dialogue_record(
    graph: NarrativeGraph,
    data: dict[str, Any],
    provenance: Provenance,
) -> str:
    """Insert/update a dialogue turn on its primary FrameNode.

    This is the compatibility bridge for the old `upsert_node("dialogue")`
    surface.  New writes land on FrameNode.dialogue and linked frame
    dialogue_ids; legacy top-level dialogue records are left untouched
    unless older saved graphs already contain them.
    """
    dialogue_id = str(
        data.get("dialogue_id")
        or data.get("text_coordinate")
        or ""
    ).strip()
    if not dialogue_id:
        raise ValueError("Missing required ID field: dialogue_id")

    primary_frame_id = _dialogue_target_frame_id(data)
    if not primary_frame_id:
        raise ValueError(
            "Dialogue upsert requires primary_visual_frame, start_frame, or frame_id"
        )
    frame = graph.frames.get(primary_frame_id)
    if frame is None:
        raise KeyError(f"Frame {primary_frame_id} not found in graph")

    for frame_id, other_frame in graph.frames.items():
        if frame_id == primary_frame_id:
            continue
        _remove_frame_dialogue_turns(other_frame, dialogue_id)

    existing_records = list(getattr(frame, "dialogue", []) or [])
    existing_index = -1
    existing_turn: FrameDialogueTurn | None = None
    for index, turn in enumerate(existing_records, start=1):
        if _dialogue_turn_matches(frame, turn, index, dialogue_id):
            existing_index = index - 1
            existing_turn = turn
            break

    turn_data = existing_turn.model_dump() if existing_turn is not None else {}
    turn_data["text_coordinate"] = dialogue_id
    for target_key, source_keys in {
        "speaker_tag": ("speaker_tag", "speaker"),
        "cast_id": ("cast_id",),
        "tone_delivery": ("tone_delivery", "performance_direction"),
        "text": ("text", "raw_line", "line"),
    }.items():
        if any(key in data for key in source_keys):
            turn_data[target_key] = str(_dialogue_data_value(data, *source_keys, default="") or "")

    try:
        turn = FrameDialogueTurn.model_validate(turn_data)
    except ValidationError as exc:
        raise _raise_schema_drift(
            exc,
            schema_class="FrameDialogueTurn",
            context="upsert_node(dialogue)",
        ) from exc

    if existing_index >= 0:
        existing_records[existing_index] = turn
        existing_records = [
            record
            for index, record in enumerate(existing_records, start=1)
            if index - 1 == existing_index
            or not _dialogue_turn_matches(frame, record, index, dialogue_id)
        ]
    else:
        existing_records.append(turn)
    _record_frame_field_write(
        frame,
        "dialogue",
        existing_records,
        provenance,
        notes=f"upsert dialogue {dialogue_id}",
    )

    linked_frame_ids = _dialogue_link_frame_ids(graph, data, primary_frame_id)
    for linked_frame_id in linked_frame_ids:
        linked_frame = graph.frames[linked_frame_id]
        dialogue_ids = list(getattr(linked_frame, "dialogue_ids", []) or [])
        if dialogue_id not in dialogue_ids:
            dialogue_ids.append(dialogue_id)
            _record_frame_field_write(
                linked_frame,
                "dialogue_ids",
                dialogue_ids,
                provenance,
                notes=f"link dialogue {dialogue_id}",
            )
        linked_frame.is_dialogue = True

    for other_frame in graph.frames.values():
        if other_frame.frame_id in linked_frame_ids:
            continue
        if dialogue_id in list(getattr(other_frame, "dialogue_ids", []) or []):
            dialogue_ids = [
                item for item in other_frame.dialogue_ids if item != dialogue_id
            ]
            _record_frame_field_write(
                other_frame,
                "dialogue_ids",
                dialogue_ids,
                provenance,
                notes=f"unlink dialogue {dialogue_id}",
            )

    if not frame.text_coordinate:
        frame.text_coordinate = dialogue_id
    if turn.speaker_tag and not frame.speaker_tag:
        frame.speaker_tag = turn.speaker_tag
    if turn.tone_delivery and not frame.tone_delivery:
        frame.tone_delivery = turn.tone_delivery

    env_updates: dict[str, Any] = {}
    if "env_medium" in data or "medium" in data:
        env_updates["medium"] = _dialogue_data_value(data, "env_medium", "medium", default=None)
    if "env_intensity" in data or "intensity" in data:
        env_updates["intensity"] = _dialogue_data_value(data, "env_intensity", "intensity", default=None)
    if "env_atmosphere" in data or "atmosphere" in data:
        env_updates["atmosphere"] = _dialogue_string_list(
            _dialogue_data_value(data, "env_atmosphere", "atmosphere", default=[])
        )
    if env_updates:
        env_data = frame.dialogue_environment.model_dump()
        env_data.update(env_updates)
        try:
            environment = FrameDialogueEnvironment.model_validate(env_data)
        except ValidationError as exc:
            raise _raise_schema_drift(
                exc,
                schema_class="FrameDialogueEnvironment",
                context="upsert_node(dialogue)",
            ) from exc
        _record_frame_field_write(
            frame,
            "dialogue_environment",
            environment,
            provenance,
            notes=f"upsert dialogue environment {dialogue_id}",
        )

    runtime_field_map = {
        "estimated_duration_sec": "estimated_dialogue_duration_sec",
        "primary_clip_duration_sec": "primary_clip_duration_sec",
        "video_extension_required": "video_extension_required",
        "video_extension_count": "video_extension_count",
        "video_extension_total_duration_sec": "video_extension_total_duration_sec",
        "video_extension_paths": "video_extension_paths",
        "video_extension_prompts": "video_extension_prompts",
    }
    for source_key, frame_key in runtime_field_map.items():
        if source_key not in data:
            continue
        value = data.get(source_key)
        if frame_key in {"video_extension_paths", "video_extension_prompts"}:
            value = _dialogue_string_list(value)
        _record_frame_field_write(
            frame,
            frame_key,
            value,
            provenance,
            notes=f"upsert dialogue runtime field {dialogue_id}",
        )
    if "video_extension_prompt" in data and "video_extension_prompts" not in data:
        prompts = list(getattr(frame, "video_extension_prompts", []) or [])
        prompt = str(data.get("video_extension_prompt") or "").strip()
        if prompt and prompt not in prompts:
            prompts.append(prompt)
            _record_frame_field_write(
                frame,
                "video_extension_prompts",
                prompts,
                provenance,
                notes=f"upsert dialogue runtime field {dialogue_id}",
            )

    if dialogue_id not in graph.dialogue_order:
        graph.dialogue_order.append(dialogue_id)
    return dialogue_id


def upsert_node(
    graph: NarrativeGraph,
    node_type: str,
    data: dict,
    provenance: dict,
) -> str:
    """Insert or update a node in the graph.

    If a node with the same ID already exists, it is updated (fields merged).
    If not, a new node is created.

    Returns the node's ID.

    Raises ValueError if provenance is missing source_prose_chunk.
    """
    try:
        prov = Provenance.model_validate(provenance)
    except ValidationError as exc:
        raise _raise_schema_drift(
            exc, schema_class="Provenance", context="upsert_node"
        ) from exc
    if not prov.source_prose_chunk.strip():
        raise ValueError(
            "REJECTED: upsert_node requires provenance.source_prose_chunk. "
            "Every graph mutation must be traceable to source text."
        )

    data["provenance"] = prov.model_dump()

    if node_type == "dialogue":
        return _upsert_frame_dialogue_record(graph, data, prov)
    if node_type == "storyboard_grid":
        node_id = str(data.get("grid_id") or "").strip()
        if not node_id:
            raise ValueError("Missing required ID field: grid_id")
        existing = graph.storyboard_grids.get(node_id)
        merged = dict(existing or {})
        merged.update(data)
        graph.storyboard_grids[node_id] = merged
        return merged

    type_to_model = {
        "cast": (CastNode, graph.cast, "cast_id"),
        "location": (LocationNode, graph.locations, "location_id"),
        "prop": (PropNode, graph.props, "prop_id"),
        "beat": (BeatNode, graph.beats, "beat_id"),
        "scene": (BeatNode, graph.beats, "beat_id"),
        "frame": (FrameNode, graph.frames, "frame_id"),
    }

    if node_type not in type_to_model:
        raise ValueError(f"Unknown node_type for upsert: {node_type}")

    if node_type in {"beat", "scene"}:
        if not data.get("beat_id") and data.get("scene_id"):
            data["beat_id"] = data["scene_id"]
        if not data.get("primary_location") and data.get("location_id"):
            data["primary_location"] = data["location_id"]

    model_cls, registry, id_field = type_to_model[node_type]
    node_id = data.get(id_field)
    if not node_id:
        raise ValueError(f"Missing required ID field: {id_field}")

    if node_id in registry:
        # Update: merge new data into existing node
        existing = registry[node_id]
        existing_dict = existing.model_dump()
        existing_dict.update(data)
        try:
            registry[node_id] = model_cls.model_validate(existing_dict)
        except ValidationError as exc:
            raise _raise_schema_drift(
                exc, schema_class=model_cls.__name__, context=f"upsert_node({node_type}) update"
            ) from exc
    else:
        # Insert new node
        try:
            registry[node_id] = model_cls.model_validate(data)
        except ValidationError as exc:
            raise _raise_schema_drift(
                exc, schema_class=model_cls.__name__, context=f"upsert_node({node_type}) insert"
            ) from exc

    # Track frame ordering
    if node_type == "frame" and node_id not in graph.frame_order:
        graph.frame_order.append(node_id)
    elif node_type in {"beat", "scene"} and node_id not in graph.beat_order:
        graph.beat_order.append(node_id)

    return node_id


def _record_index_by_id(records: list[Any], id_attr: str, entity_id: str) -> int:
    for index, record in enumerate(records):
        if getattr(record, id_attr, None) == entity_id:
            return index
    return -1


def upsert_frame_cast_record(
    graph: NarrativeGraph,
    frame_id: str,
    cast_id: str,
    data: dict,
) -> FrameCastVisible:
    """Insert or update a frame-owned cast record."""
    frame = graph.frames.get(frame_id)
    if frame is None:
        raise KeyError(f"Frame {frame_id} not found in graph")
    records = list(getattr(frame, "cast_visible", []) or [])
    index = _record_index_by_id(records, "cast_id", cast_id)
    existing = records[index].model_dump() if index >= 0 else {"cast_id": cast_id}
    existing.update({k: v for k, v in data.items() if k not in {"frame_id", "provenance", "delta_fields"}})
    existing["cast_id"] = cast_id
    existing["frame_id"] = frame_id
    try:
        record = FrameCastVisible.model_validate(existing)
    except ValidationError as exc:
        raise _raise_schema_drift(
            exc, schema_class="FrameCastVisible", context="upsert_frame_cast_record"
        ) from exc
    if index >= 0:
        records[index] = record
    else:
        records.append(record)
    frame.cast_visible = records
    if cast_id not in frame.cast_ids:
        frame.cast_ids.append(cast_id)
    return record


def upsert_frame_prop_record(
    graph: NarrativeGraph,
    frame_id: str,
    prop_id: str,
    data: dict,
) -> FramePropVisible:
    """Insert or update a frame-owned prop record."""
    frame = graph.frames.get(frame_id)
    if frame is None:
        raise KeyError(f"Frame {frame_id} not found in graph")
    records = list(getattr(frame, "prop_visible", []) or [])
    index = _record_index_by_id(records, "prop_id", prop_id)
    existing = records[index].model_dump() if index >= 0 else {"prop_id": prop_id}
    existing.update({k: v for k, v in data.items() if k not in {"frame_id", "provenance", "delta_fields"}})
    existing["prop_id"] = prop_id
    existing["frame_id"] = frame_id
    try:
        record = FramePropVisible.model_validate(existing)
    except ValidationError as exc:
        raise _raise_schema_drift(
            exc, schema_class="FramePropVisible", context="upsert_frame_prop_record"
        ) from exc
    if index >= 0:
        records[index] = record
    else:
        records.append(record)
    frame.prop_visible = records
    if prop_id not in frame.prop_ids:
        frame.prop_ids.append(prop_id)
    return record


def upsert_frame_location_state(
    graph: NarrativeGraph,
    frame_id: str,
    location_id: str,
    data: dict,
) -> dict[str, Any]:
    """Insert or update frame-owned location mutation fields."""
    frame = graph.frames.get(frame_id)
    if frame is None:
        raise KeyError(f"Frame {frame_id} not found in graph")
    if location_id:
        frame.location_id = location_id
    if "condition_modifiers" in data:
        frame.location_condition_modifiers = list(data.get("condition_modifiers") or [])
    if "atmosphere_override" in data:
        frame.location_atmosphere_override = str(data.get("atmosphere_override") or "")
    if "lighting_override" in data:
        frame.location_lighting_override = str(data.get("lighting_override") or "")
    if "damage_level" in data:
        frame.location_damage_level = str(data.get("damage_level") or "none")
    return get_frame_location_state(graph, frame_id, location_id) or {
        "location_id": location_id,
        "frame_id": frame_id,
        "condition_modifiers": [],
        "atmosphere_override": "",
        "lighting_override": "",
        "damage_level": "none",
    }


# ═══════════════════════════════════════════════════════════════════════════════
# EDGE OPERATIONS
# ═══════════════════════════════════════════════════════════════════════════════


def create_edge(
    graph: NarrativeGraph,
    source_id: str,
    target_id: str,
    edge_type: str,
    provenance: dict,
    weight: float = 1.0,
    start_frame: Optional[str] = None,
    end_frame: Optional[str] = None,
    metadata: Optional[dict] = None,
) -> GraphEdge:
    """Create a new edge in the graph.

    For temporal edges (possession, state changes), use start_frame/end_frame.
    """
    try:
        prov = Provenance.model_validate(provenance)
    except ValidationError as exc:
        raise _raise_schema_drift(
            exc, schema_class="Provenance", context="create_edge"
        ) from exc
    if not prov.source_prose_chunk.strip():
        raise ValueError("REJECTED: edge creation requires provenance.source_prose_chunk.")

    edge_id = canonical_edge_id(source_id, edge_type, target_id)
    for existing in graph.edges:
        if existing.edge_id == edge_id:
            existing.weight = weight
            existing.start_frame = start_frame
            existing.end_frame = end_frame
            existing.metadata = metadata or {}
            existing.provenance = prov
            return existing

    edge = GraphEdge(
        edge_id=edge_id,
        source_id=source_id,
        target_id=target_id,
        edge_type=EdgeType(edge_type),
        weight=weight,
        start_frame=start_frame,
        end_frame=end_frame,
        metadata=metadata or {},
        provenance=prov,
    )
    graph.edges.append(edge)
    return edge


def close_temporal_edge(
    graph: NarrativeGraph,
    source_id: str,
    target_id: str,
    edge_type: str,
    end_frame: str,
) -> bool:
    """Close an open temporal edge by setting its end_frame.

    Used when a possession ends, a state resolves, etc.
    Returns True if an edge was found and closed, False otherwise.
    """
    for edge in graph.edges:
        if (
            edge.source_id == source_id
            and edge.target_id == target_id
            and edge.edge_type == edge_type
            and edge.end_frame is None
        ):
            edge.end_frame = end_frame
            return True
    return False


# ═══════════════════════════════════════════════════════════════════════════════
# CONTINUITY & CONFLICT DETECTION
# ═══════════════════════════════════════════════════════════════════════════════


class ContinuityConflict:
    """A detected continuity error in the graph."""

    def __init__(
        self,
        conflict_type: str,
        node_id: str,
        conflicting_node_id: Optional[str],
        reason: str,
        frame_id: str,
        severity: str = "warning",  # "warning" | "error" | "critical"
    ):
        self.conflict_type = conflict_type
        self.node_id = node_id
        self.conflicting_node_id = conflicting_node_id
        self.reason = reason
        self.frame_id = frame_id
        self.severity = severity

    def to_dict(self) -> dict:
        return {
            "conflict_type": self.conflict_type,
            "node_id": self.node_id,
            "conflicting_node_id": self.conflicting_node_id,
            "reason": self.reason,
            "frame_id": self.frame_id,
            "severity": self.severity,
        }


def check_continuity(graph: NarrativeGraph, frame_id: str) -> list[ContinuityConflict]:
    """Run continuity checks against a frame and its predecessors.

    Checks:
    1. Prop possession: if frame says cast holds prop, does prev frame
       have the prop held by same cast or transferred?
    2. Cast presence: if cast is SUBJECT in this frame, were they in
       the scene at all?
    3. Dialogue speaker: is the dialogue speaker present in the frame?
    4. Bidirectional link consistency: previous_frame_id / next_frame_id
       must be reciprocal (A.next=B ↔ B.prev=A).
    5. Continuity chain validation: if continuity_chain is True, same
       beat_id and location_id as previous frame.
    6. Sequence index ordering: sequence_index must be monotonically
       increasing along the chain.
    7. FOLLOWS edge existence: a FOLLOWS edge must exist between
       linked frames.
    """
    conflicts: list[ContinuityConflict] = []
    frame = graph.frames.get(frame_id)
    if not frame:
        return conflicts

    scene = graph.beats.get(frame.beat_id)
    prev_frame = graph.frames.get(frame.previous_frame_id) if frame.previous_frame_id else None
    frame_cast_states = get_frame_cast_records(graph, frame_id)
    prev_cast_states = (
        get_frame_cast_records(graph, prev_frame.frame_id)
        if prev_frame else []
    )

    # 1. Prop possession continuity
    for cs in frame_cast_states:
        for prop_id in cs.props_held:
            if prev_frame:
                # Check if anyone else was holding this prop in prev frame
                prev_holder = None
                for prev_cs in prev_cast_states:
                    if prop_id in prev_cs.props_held:
                        prev_holder = prev_cs.cast_id
                        break
                if prev_holder and prev_holder != cs.cast_id:
                    # Prop changed hands — check if there's a TRANSFERRED state
                    ps = next(
                        (record for record in get_frame_prop_records(graph, frame_id) if record.prop_id == prop_id),
                        None,
                    )
                    if not ps or ps.frame_role != "transferred":
                        conflicts.append(ContinuityConflict(
                            conflict_type="prop_possession",
                            node_id=f"{cs.cast_id}@{frame_id}",
                            conflicting_node_id=f"{prev_holder}@{frame.previous_frame_id}",
                            reason=(
                                f"{cs.cast_id} holds {prop_id} in {frame_id} but "
                                f"{prev_holder} held it in {frame.previous_frame_id} "
                                f"with no transfer marked"
                            ),
                            frame_id=frame_id,
                            severity="error",
                        ))

    # 2. Cast scene presence
    if scene:
        for cs in frame_cast_states:
            if cs.frame_role in ("subject", "object", "background"):
                if cs.cast_id not in scene.cast_present:
                    conflicts.append(ContinuityConflict(
                        conflict_type="cast_presence",
                        node_id=cs.cast_id,
                        conflicting_node_id=scene.beat_id,
                        reason=(
                            f"{cs.cast_id} is {cs.frame_role} in {frame_id} but "
                            f"not listed in beat {scene.beat_id} cast_present"
                        ),
                        frame_id=frame_id,
                        severity="error",
                    ))

    # 3. Dialogue speaker presence
    records_by_id = dialogue_records_by_id(graph)
    for did in frame.dialogue_ids:
        dialogue = records_by_id.get(did)
        if dialogue:
            speaker_cast_id = str(dialogue.get("cast_id") or "").strip()
            primary_visual_frame = str(dialogue.get("primary_visual_frame") or dialogue.get("frame_id") or "").strip()
            cast_ids_in_frame = {cs.cast_id for cs in frame_cast_states
                                 if cs.frame_role != "referenced"}
            if speaker_cast_id and speaker_cast_id not in cast_ids_in_frame:
                # Not necessarily an error — could be a J-cut (audio before visual)
                # Only flag if this is the primary_visual_frame
                if primary_visual_frame == frame_id:
                    conflicts.append(ContinuityConflict(
                        conflict_type="dialogue_speaker_absent",
                        node_id=did,
                        conflicting_node_id=frame_id,
                        reason=(
                            f"Dialogue {did} speaker {speaker_cast_id} is the primary "
                            f"visual target but not physically present in {frame_id}"
                        ),
                        frame_id=frame_id,
                        severity="critical",
                    ))

            # Dialogue speaker is a redundant display-name copy of
            # graph.cast[cast_id].name. If a cast is renamed via the UI this
            # field goes stale and leaks through to caption rendering / audio
            # prompt turns. Surface the drift as a warning so operators can fix it.
            speaker = str(dialogue.get("speaker") or "").strip()
            cast_node = graph.cast.get(speaker_cast_id)
            if cast_node and speaker and cast_node.name:
                if speaker.lower() != cast_node.name.strip().lower():
                    conflicts.append(ContinuityConflict(
                        conflict_type="dialogue_speaker_name_drift",
                        node_id=did,
                        conflicting_node_id=speaker_cast_id,
                        reason=(
                            f"Dialogue {did} speaker='{speaker}' but "
                            f"cast {speaker_cast_id}.name='{cast_node.name}' "
                            f"drifted from canonical cast name"
                        ),
                        frame_id=frame_id,
                        severity="warning",
                    ))

    # 4. Bidirectional frame link consistency
    #    If this frame points backward via previous_frame_id, the previous
    #    frame's next_frame_id must point back here.  And vice-versa.
    if frame.previous_frame_id:
        if prev_frame is None:
            conflicts.append(ContinuityConflict(
                conflict_type="broken_link",
                node_id=frame_id,
                conflicting_node_id=frame.previous_frame_id,
                reason=(
                    f"{frame_id} has previous_frame_id={frame.previous_frame_id} "
                    f"but that frame does not exist in the graph"
                ),
                frame_id=frame_id,
                severity="error",
            ))
        elif prev_frame.next_frame_id != frame_id:
            conflicts.append(ContinuityConflict(
                conflict_type="bidirectional_link_mismatch",
                node_id=frame_id,
                conflicting_node_id=frame.previous_frame_id,
                reason=(
                    f"{frame_id}.previous_frame_id={frame.previous_frame_id} but "
                    f"{frame.previous_frame_id}.next_frame_id="
                    f"{prev_frame.next_frame_id} (expected {frame_id})"
                ),
                frame_id=frame_id,
                severity="warning",
            ))

    if frame.next_frame_id:
        next_frame = graph.frames.get(frame.next_frame_id)
        if next_frame is None:
            conflicts.append(ContinuityConflict(
                conflict_type="broken_link",
                node_id=frame_id,
                conflicting_node_id=frame.next_frame_id,
                reason=(
                    f"{frame_id} has next_frame_id={frame.next_frame_id} "
                    f"but that frame does not exist in the graph"
                ),
                frame_id=frame_id,
                severity="error",
            ))
        elif next_frame.previous_frame_id != frame_id:
            conflicts.append(ContinuityConflict(
                conflict_type="bidirectional_link_mismatch",
                node_id=frame_id,
                conflicting_node_id=frame.next_frame_id,
                reason=(
                    f"{frame_id}.next_frame_id={frame.next_frame_id} but "
                    f"{frame.next_frame_id}.previous_frame_id="
                    f"{next_frame.previous_frame_id} (expected {frame_id})"
                ),
                frame_id=frame_id,
                severity="warning",
            ))

    # 5. Continuity chain validation
    #    If continuity_chain is True, the frame must share the same beat_id
    #    and location_id as its predecessor.
    if frame.continuity_chain and prev_frame:
        if frame.beat_id != prev_frame.beat_id:
            conflicts.append(ContinuityConflict(
                conflict_type="continuity_chain_scene_mismatch",
                node_id=frame_id,
                conflicting_node_id=frame.previous_frame_id,
                reason=(
                    f"{frame_id} has continuity_chain=True but beat_id="
                    f"{frame.beat_id} differs from previous frame "
                    f"{frame.previous_frame_id} beat_id={prev_frame.beat_id}"
                ),
                frame_id=frame_id,
                severity="error",
            ))
        if frame.location_id != prev_frame.location_id:
            conflicts.append(ContinuityConflict(
                conflict_type="continuity_chain_location_mismatch",
                node_id=frame_id,
                conflicting_node_id=frame.previous_frame_id,
                reason=(
                    f"{frame_id} has continuity_chain=True but location_id="
                    f"{frame.location_id} differs from previous frame "
                    f"{frame.previous_frame_id} location_id={prev_frame.location_id}"
                ),
                frame_id=frame_id,
                severity="error",
            ))
    elif frame.continuity_chain and not frame.previous_frame_id:
        conflicts.append(ContinuityConflict(
            conflict_type="continuity_chain_no_predecessor",
            node_id=frame_id,
            conflicting_node_id=None,
            reason=(
                f"{frame_id} has continuity_chain=True but no "
                f"previous_frame_id is set"
            ),
            frame_id=frame_id,
            severity="warning",
        ))

    # 6. Sequence index ordering
    #    If this frame has a predecessor, its sequence_index must be strictly
    #    greater than the predecessor's.
    if prev_frame:
        if frame.sequence_index <= prev_frame.sequence_index:
            conflicts.append(ContinuityConflict(
                conflict_type="sequence_index_non_monotonic",
                node_id=frame_id,
                conflicting_node_id=frame.previous_frame_id,
                reason=(
                    f"{frame_id} sequence_index={frame.sequence_index} is not "
                    f"greater than predecessor {frame.previous_frame_id} "
                    f"sequence_index={prev_frame.sequence_index}"
                ),
                frame_id=frame_id,
                severity="error",
            ))

    # 7. FOLLOWS edge existence
    #    If this frame has a previous_frame_id, there should be a FOLLOWS
    #    edge from the previous frame to this one.
    if frame.previous_frame_id:
        has_follows_edge = any(
            e.source_id == frame.previous_frame_id
            and e.target_id == frame_id
            and e.edge_type == EdgeType.FOLLOWS
            for e in graph.edges
        )
        if not has_follows_edge:
            conflicts.append(ContinuityConflict(
                conflict_type="missing_follows_edge",
                node_id=frame_id,
                conflicting_node_id=frame.previous_frame_id,
                reason=(
                    f"No FOLLOWS edge from {frame.previous_frame_id} → "
                    f"{frame_id} despite previous_frame_id link"
                ),
                frame_id=frame_id,
                severity="warning",
            ))

    # 8. Dialogue-to-frame assignment consistency
    #    a) dialogue_ids on the frame must match temporal span resolution
    #    b) legacy DIALOGUE_SPANS edges must exist for legacy dialogue nodes
    #    c) legacy SPOKEN_BY edges must exist for legacy dialogue nodes
    for did in (frame.dialogue_ids or []):
        dialogue = records_by_id.get(did)
        if not dialogue:
            conflicts.append(ContinuityConflict(
                conflict_type="dialogue_id_dangling",
                node_id=frame_id,
                conflicting_node_id=did,
                reason=(
                    f"{frame_id} references dialogue {did} in dialogue_ids "
                    f"but no dialogue record exists in the graph"
                ),
                frame_id=frame_id,
                severity="error",
            ))
            continue

        # Check temporal span includes this frame
        start_frame = str(dialogue.get("start_frame") or dialogue.get("frame_id") or "")
        end_frame = str(dialogue.get("end_frame") or start_frame)
        if (
            did in graph.dialogue
            and frame_id not in set(dialogue.get("reaction_frame_ids") or [])
            and not _frame_in_span(graph, frame_id, start_frame, end_frame)
        ):
            conflicts.append(ContinuityConflict(
                conflict_type="dialogue_span_mismatch",
                node_id=did,
                conflicting_node_id=frame_id,
                reason=(
                    f"Dialogue {did} listed in {frame_id}.dialogue_ids but "
                    f"frame is outside temporal span "
                    f"({start_frame}→{end_frame})"
                ),
                frame_id=frame_id,
                severity="warning",
            ))

        if did not in graph.dialogue:
            continue

        # Check legacy DIALOGUE_SPANS edge exists
        has_spans_edge = any(
            e.source_id == did
            and e.target_id == frame_id
            and e.edge_type == EdgeType.DIALOGUE_SPANS
            for e in graph.edges
        )
        if not has_spans_edge:
            conflicts.append(ContinuityConflict(
                conflict_type="missing_dialogue_spans_edge",
                node_id=did,
                conflicting_node_id=frame_id,
                reason=(
                    f"No DIALOGUE_SPANS edge from {did} → {frame_id} "
                    f"despite dialogue_ids assignment"
                ),
                frame_id=frame_id,
                severity="warning",
            ))

        # Check legacy SPOKEN_BY edge exists
        speaker_cast_id = str(dialogue.get("cast_id") or "").strip()
        has_spoken_edge = any(
            e.source_id == did
            and e.target_id == speaker_cast_id
            and e.edge_type == EdgeType.SPOKEN_BY
            for e in graph.edges
        )
        if not has_spoken_edge:
            conflicts.append(ContinuityConflict(
                conflict_type="missing_spoken_by_edge",
                node_id=did,
                conflicting_node_id=speaker_cast_id,
                reason=(
                    f"No SPOKEN_BY edge from {did} → {speaker_cast_id}"
                ),
                frame_id=frame_id,
                severity="warning",
            ))

    # 9. is_dialogue flag consistency
    #    If frame has dialogue_ids, is_dialogue should be True.
    #    If frame has no dialogue_ids but is within a dialogue span, warn.
    if frame.dialogue_ids and not frame.is_dialogue:
        conflicts.append(ContinuityConflict(
            conflict_type="is_dialogue_flag_mismatch",
            node_id=frame_id,
            conflicting_node_id=None,
            reason=(
                f"{frame_id} has dialogue_ids={frame.dialogue_ids} "
                f"but is_dialogue=False"
            ),
            frame_id=frame_id,
            severity="warning",
        ))
    # Check reverse: frame is within a dialogue span but has no dialogue_ids
    if not frame.dialogue_ids:
        for dialogue in iter_frame_dialogue_records(graph):
            did = str(dialogue.get("dialogue_id") or "").strip()
            start_frame = str(dialogue.get("start_frame") or dialogue.get("frame_id") or "")
            end_frame = str(dialogue.get("end_frame") or start_frame)
            if did and _frame_in_span(graph, frame_id, start_frame, end_frame):
                conflicts.append(ContinuityConflict(
                    conflict_type="dialogue_span_not_linked",
                    node_id=did,
                    conflicting_node_id=frame_id,
                    reason=(
                        f"Dialogue {did} span ({start_frame}→"
                        f"{end_frame}) covers {frame_id} but "
                        f"frame has no dialogue_ids set"
                    ),
                    frame_id=frame_id,
                    severity="warning",
                ))
                break  # One warning is enough per frame

    # 10. Reaction frame validation
    #     If this frame is listed as a reaction_frame for a dialogue record,
    #     the dialogue speaker should NOT be the camera subject here.
    for did, dialogue in records_by_id.items():
        if frame_id in set(dialogue.get("reaction_frame_ids") or []):
            speaker_cast_id = str(dialogue.get("cast_id") or "").strip()
            for cs in frame_cast_states:
                if cs.cast_id == speaker_cast_id and cs.frame_role == "subject":
                    conflicts.append(ContinuityConflict(
                        conflict_type="reaction_frame_shows_speaker",
                        node_id=did,
                        conflicting_node_id=frame_id,
                        reason=(
                            f"{frame_id} is a reaction_frame for {did} but "
                            f"the speaker {speaker_cast_id} is the subject; "
                            f"reaction frames should show the listener"
                        ),
                        frame_id=frame_id,
                        severity="warning",
                    ))

    return conflicts


def check_dialogue_ordering(graph: NarrativeGraph) -> list[ContinuityConflict]:
    """Validate dialogue ordering is monotonically consistent with frame order.

    Checks:
    1. dialogue records have monotonically increasing 'order' field
    2. start_frame of each dialogue is at or after the start_frame of the previous
    3. Every dialogue's primary_visual_frame, start_frame, end_frame exist in graph
    """
    conflicts: list[ContinuityConflict] = []

    prev_order = -1
    prev_start_idx = -1
    dialogue_records = list(iter_frame_dialogue_records(graph))
    records_by_id = {
        str(record.get("dialogue_id") or ""): record
        for record in dialogue_records
        if str(record.get("dialogue_id") or "")
    }

    for did in graph.dialogue_order:
        if did not in records_by_id:
            conflicts.append(ContinuityConflict(
                conflict_type="dialogue_order_dangling",
                node_id=did,
                conflicting_node_id=None,
                reason=f"Dialogue {did} in dialogue_order but no dialogue record exists",
                frame_id="",
                severity="error",
            ))

    for record in dialogue_records:
        did = str(record.get("dialogue_id") or "").strip()
        if not did:
            continue
        start_frame = str(record.get("start_frame") or record.get("frame_id") or "").strip()
        end_frame = str(record.get("end_frame") or start_frame).strip()
        primary_frame = str(record.get("primary_visual_frame") or record.get("frame_id") or "").strip()
        try:
            order = int(record.get("order", 0) or 0)
        except (TypeError, ValueError):
            order = 0

        # 1. Order field monotonic
        if order <= prev_order:
            conflicts.append(ContinuityConflict(
                conflict_type="dialogue_order_non_monotonic",
                node_id=did,
                conflicting_node_id=None,
                reason=(
                    f"Dialogue {did} order={order} is not greater "
                    f"than previous order={prev_order}"
                ),
                frame_id=primary_frame,
                severity="error",
            ))
        prev_order = order

        # 2. Temporal ordering vs frame_order
        try:
            start_idx = graph.frame_order.index(start_frame)
            if start_idx < prev_start_idx:
                conflicts.append(ContinuityConflict(
                    conflict_type="dialogue_temporal_regression",
                    node_id=did,
                    conflicting_node_id=None,
                    reason=(
                        f"Dialogue {did} start_frame={start_frame} "
                        f"appears earlier in frame_order than previous dialogue's start"
                    ),
                    frame_id=start_frame,
                    severity="warning",
                ))
            prev_start_idx = start_idx
        except ValueError:
            conflicts.append(ContinuityConflict(
                conflict_type="dialogue_frame_missing",
                node_id=did,
                conflicting_node_id=start_frame,
                reason=f"Dialogue {did} start_frame={start_frame} not in frame_order",
                frame_id=start_frame,
                severity="error",
            ))

        # 3. All referenced frames exist
        for label, fid in [
            ("start_frame", start_frame),
            ("end_frame", end_frame),
            ("primary_visual_frame", primary_frame),
        ]:
            if fid not in graph.frames:
                conflicts.append(ContinuityConflict(
                    conflict_type="dialogue_frame_missing",
                    node_id=did,
                    conflicting_node_id=fid,
                    reason=f"Dialogue {did} {label}={fid} does not exist in graph.frames",
                    frame_id=fid,
                    severity="error",
                ))

        # end_frame must be at or after start_frame
        try:
            si = graph.frame_order.index(start_frame)
            ei = graph.frame_order.index(end_frame)
            if ei < si:
                conflicts.append(ContinuityConflict(
                    conflict_type="dialogue_span_inverted",
                    node_id=did,
                    conflicting_node_id=None,
                    reason=(
                        f"Dialogue {did} end_frame={end_frame} "
                        f"comes before start_frame={start_frame}"
                    ),
                    frame_id=start_frame,
                    severity="error",
                ))
        except ValueError:
            pass  # Already caught above

    return conflicts


# ═══════════════════════════════════════════════════════════════════════════════
# PROVENANCE TRACING & SURGICAL CORRECTION
# ═══════════════════════════════════════════════════════════════════════════════


def _field_provenance_entry(frame: FrameNode, field_path: str) -> Optional[dict[str, Any]]:
    fp_map = getattr(frame, "field_provenance", None)
    if not isinstance(fp_map, dict):
        return None
    entry = fp_map.get(field_path)
    if entry is None:
        return None
    if hasattr(entry, "model_dump"):
        return entry.model_dump(mode="json")
    if isinstance(entry, dict):
        return dict(entry)
    return None


def _dialogue_provenance_from_frame(frame: FrameNode) -> tuple[dict[str, Any], Optional[dict[str, Any]]]:
    field_entry = _field_provenance_entry(frame, "dialogue")
    fallback = frame.provenance.model_dump() if getattr(frame, "provenance", None) else {}
    if field_entry:
        writer = str(field_entry.get("written_by") or "").strip()
        written_at = field_entry.get("written_at")
        return (
            {
                "source_prose_chunk": field_entry.get("source_chunk") or fallback.get("source_prose_chunk", ""),
                "chunk_index": fallback.get("chunk_index"),
                "generated_by": writer or fallback.get("generated_by", ""),
                "confidence": field_entry.get("confidence")
                if field_entry.get("confidence") is not None
                else fallback.get("confidence", 1.0),
                "created_at": fallback.get("created_at") or written_at,
                "last_modified_at": written_at or fallback.get("last_modified_at"),
                "last_modified_by": writer or fallback.get("last_modified_by"),
                "supersedes": fallback.get("supersedes"),
                "run_id": field_entry.get("run_id") or fallback.get("run_id"),
            },
            field_entry,
        )
    return fallback, None


def trace_provenance(graph: NarrativeGraph, node_id: str) -> Optional[dict]:
    """Trace the provenance of any graph node.

    Returns the Provenance dict including source_prose_chunk,
    generated_by agent, confidence, and timestamps.
    """
    # Check all registries
    for registry_name, registry in [
        ("cast", graph.cast),
        ("location", graph.locations),
        ("prop", graph.props),
        ("beat", graph.beats),
        ("frame", graph.frames),
        ("storyboard_grid", graph.storyboard_grids),
    ]:
        if node_id in registry:
            node = registry[node_id]
            prov = node.get("provenance") if isinstance(node, dict) else (node.provenance if hasattr(node, "provenance") else None)
            if isinstance(prov, dict):
                return {
                    "registry": registry_name,
                    "node_id": node_id,
                    "provenance": prov,
                }
            if prov:
                return {
                    "registry": registry_name,
                    "node_id": node_id,
                    "provenance": prov.model_dump(),
                }

    dialogue_record = dialogue_records_by_id(graph).get(node_id)
    if dialogue_record is not None:
        frame_id = str(
            dialogue_record.get("frame_id")
            or dialogue_record.get("primary_visual_frame")
            or dialogue_record.get("start_frame")
            or ""
        ).strip()
        frame = graph.frames.get(frame_id)
        if frame is not None:
            provenance, field_provenance = _dialogue_provenance_from_frame(frame)
            if field_provenance is not None:
                return {
                    "registry": "dialogue",
                    "node_id": node_id,
                    "frame_id": frame_id,
                    "provenance": provenance,
                    "field_provenance": field_provenance,
                }

        legacy_node = graph.dialogue.get(node_id)
        legacy_provenance = (
            legacy_node.get("provenance")
            if isinstance(legacy_node, dict)
            else getattr(legacy_node, "provenance", None)
        )
        if legacy_provenance:
            provenance_payload = (
                dict(legacy_provenance)
                if isinstance(legacy_provenance, dict)
                else legacy_provenance.model_dump()
            )
            return {
                "registry": "dialogue",
                "node_id": node_id,
                "provenance": provenance_payload,
            }

        if frame is not None:
            provenance, _field_provenance = _dialogue_provenance_from_frame(frame)
            return {
                "registry": "dialogue",
                "node_id": node_id,
                "frame_id": frame_id,
                "provenance": provenance,
            }

    # Check edges
    for edge in graph.edges:
        if edge.edge_id == node_id:
            return {
                "registry": "edge",
                "node_id": node_id,
                "provenance": edge.provenance.model_dump(),
            }

    return None


def _clear_dialogue_frame_fields_if_empty(frame: FrameNode, dialogue_id: str) -> None:
    if getattr(frame, "dialogue", None) or getattr(frame, "dialogue_ids", None):
        return
    frame.is_dialogue = False
    if frame.text_coordinate == dialogue_id:
        frame.text_coordinate = ""
    frame.speaker_tag = ""
    frame.tone_delivery = ""
    frame.dialogue_environment = FrameDialogueEnvironment()
    frame.estimated_dialogue_duration_sec = None
    frame.primary_clip_duration_sec = None
    frame.video_extension_required = False
    frame.video_extension_count = 0
    frame.video_extension_total_duration_sec = 0.0
    frame.video_extension_paths = []
    frame.video_extension_prompts = []


def _prune_frame_dialogue_record(
    graph: NarrativeGraph,
    dialogue_id: str,
    removed: dict[str, list[str]],
    *,
    cascade: bool,
) -> bool:
    found = dialogue_id in dialogue_records_by_id(graph)

    for frame in graph.frames.values():
        removed_turns = _remove_frame_dialogue_turns(frame, dialogue_id)
        if removed_turns:
            found = True
            removed["states"].append(f"frame_dialogue:{dialogue_id}@{frame.frame_id}")

        removed_link = False
        if dialogue_id in list(getattr(frame, "dialogue_ids", []) or []):
            frame.dialogue_ids = [
                item for item in frame.dialogue_ids if item != dialogue_id
            ]
            found = True
            removed_link = True
            removed["states"].append(f"frame_dialogue_link:{dialogue_id}@{frame.frame_id}")

        if removed_turns or removed_link:
            _clear_dialogue_frame_fields_if_empty(frame, dialogue_id)

    if not found:
        return False

    dialogue_marker = f"dialogue:{dialogue_id}"
    if dialogue_marker not in removed["nodes"]:
        removed["nodes"].append(dialogue_marker)

    while dialogue_id in graph.dialogue_order:
        graph.dialogue_order.remove(dialogue_id)

    if cascade:
        before = len(graph.edges)
        graph.edges = [
            edge for edge in graph.edges
            if edge.source_id != dialogue_id and edge.target_id != dialogue_id
        ]
        removed["edges"].extend(
            [f"edge (cascade from {dialogue_id})"] * (before - len(graph.edges))
        )

    return True


def prune_and_revert(
    graph: NarrativeGraph,
    node_id: str,
    cascade: bool = True,
) -> dict:
    """Remove a node/edge and optionally cascade-remove dependents.

    If cascade=True, also removes:
    - Edges that reference this node as source or target
    - Frame states that reference this node
    - Dialogue nodes that reference removed frames

    Returns a summary of what was removed.
    """
    removed = {"nodes": [], "edges": [], "states": []}

    # Try removing from each registry
    for registry_name, registry, id_field in [
        ("cast", graph.cast, "cast_id"),
        ("location", graph.locations, "location_id"),
        ("prop", graph.props, "prop_id"),
        ("beat", graph.beats, "beat_id"),
        ("frame", graph.frames, "frame_id"),
        ("dialogue", graph.dialogue, "dialogue_id"),
    ]:
        if node_id in registry:
            del registry[node_id]
            removed["nodes"].append(f"{registry_name}:{node_id}")

            if cascade:
                # Remove edges referencing this node
                before = len(graph.edges)
                graph.edges = [
                    e for e in graph.edges
                    if e.source_id != node_id and e.target_id != node_id
                ]
                removed["edges"].extend(
                    [f"edge (cascade from {node_id})"] * (before - len(graph.edges))
                )

                # Remove frame-owned references to the deleted node.
                for frame in graph.frames.values():
                    before_cast = len(frame.cast_visible)
                    frame.cast_visible = [
                        record for record in frame.cast_visible
                        if record.cast_id != node_id
                    ]
                    if len(frame.cast_visible) != before_cast:
                        removed["states"].append(f"frame_cast_record:{node_id}@{frame.frame_id}")
                    before_prop = len(frame.prop_visible)
                    frame.prop_visible = [
                        record for record in frame.prop_visible
                        if record.prop_id != node_id and record.holder_cast_id != node_id
                    ]
                    if len(frame.prop_visible) != before_prop:
                        removed["states"].append(f"frame_prop_record:{node_id}@{frame.frame_id}")
                    frame.cast_ids = [cast_id for cast_id in frame.cast_ids if cast_id != node_id]
                    frame.prop_ids = [prop_id for prop_id in frame.prop_ids if prop_id != node_id]
                    if frame.location_id == node_id:
                        frame.location_id = None
                        frame.location_condition_modifiers = []
                        frame.location_atmosphere_override = ""
                        frame.location_lighting_override = ""
                        frame.location_damage_level = "none"
                        removed["states"].append(f"frame_location_state:{node_id}@{frame.frame_id}")

            # Remove from ordered lists
            if node_id in graph.frame_order:
                graph.frame_order.remove(node_id)
            if node_id in graph.beat_order:
                graph.beat_order.remove(node_id)
            if node_id in graph.dialogue_order:
                graph.dialogue_order.remove(node_id)

            break

    _prune_frame_dialogue_record(graph, node_id, removed, cascade=cascade)

    # Also try removing a direct frame-owned record id in the form
    # "{entity_id}@{frame_id}".
    if "@" in node_id:
        entity_id, _, frame_id = node_id.partition("@")
        frame = graph.frames.get(frame_id)
        if frame:
            before_cast = len(frame.cast_visible)
            frame.cast_visible = [record for record in frame.cast_visible if record.cast_id != entity_id]
            if len(frame.cast_visible) != before_cast:
                removed["states"].append(f"frame_cast_record:{node_id}")
            before_prop = len(frame.prop_visible)
            frame.prop_visible = [record for record in frame.prop_visible if record.prop_id != entity_id]
            if len(frame.prop_visible) != before_prop:
                removed["states"].append(f"frame_prop_record:{node_id}")
            if frame.location_id == entity_id:
                frame.location_condition_modifiers = []
                frame.location_atmosphere_override = ""
                frame.location_lighting_override = ""
                frame.location_damage_level = "none"
                removed["states"].append(f"frame_location_state:{node_id}")

    # Try removing edges by edge_id
    before = len(graph.edges)
    graph.edges = [e for e in graph.edges if e.edge_id != node_id]
    if len(graph.edges) < before:
        removed["edges"].append(f"edge:{node_id}")

    return removed


# ═══════════════════════════════════════════════════════════════════════════════
# FRAME RECORD PROPAGATION — Copy-and-mutate frame-owned state records
# ═══════════════════════════════════════════════════════════════════════════════


def propagate_cast_state(
    graph: NarrativeGraph,
    cast_id: str,
    from_frame_id: str,
    to_frame_id: str,
    mutations: Optional[dict] = None,
    provenance: Optional[dict] = None,
) -> FrameCastVisible:
    """Copy a cast member's frame-owned record and apply mutations."""
    prev_state = next(
        (record for record in get_frame_cast_records(graph, from_frame_id) if record.cast_id == cast_id),
        None,
    )
    if prev_state:
        new_data = prev_state.model_dump()
    else:
        new_data = FrameCastVisible(cast_id=cast_id).model_dump()

    if mutations:
        for field, value in mutations.items():
            if field in ("cast_id", "frame_id", "provenance"):
                continue
            new_data[field] = value
    return upsert_frame_cast_record(graph, to_frame_id, cast_id, new_data)


def propagate_prop_state(
    graph: NarrativeGraph,
    prop_id: str,
    from_frame_id: str,
    to_frame_id: str,
    mutations: Optional[dict] = None,
    provenance: Optional[dict] = None,
) -> FramePropVisible:
    """Copy a prop's frame-owned record and apply mutations."""
    prev_state = next(
        (record for record in get_frame_prop_records(graph, from_frame_id) if record.prop_id == prop_id),
        None,
    )
    if prev_state:
        new_data = prev_state.model_dump()
    else:
        new_data = FramePropVisible(prop_id=prop_id).model_dump()

    if mutations:
        for field, value in mutations.items():
            if field in ("prop_id", "frame_id", "provenance"):
                continue
            new_data[field] = value
    return upsert_frame_prop_record(graph, to_frame_id, prop_id, new_data)


def propagate_location_state(
    graph: NarrativeGraph,
    location_id: str,
    from_frame_id: str,
    to_frame_id: str,
    mutations: Optional[dict] = None,
    provenance: Optional[dict] = None,
) -> dict[str, Any]:
    """Copy a location's frame-owned mutation fields and apply changes."""
    prev_state = get_frame_location_state(graph, from_frame_id, location_id)
    new_data = dict(prev_state or {})
    if mutations:
        for field, value in mutations.items():
            if field in ("location_id", "frame_id", "provenance"):
                continue
            new_data[field] = value
    return upsert_frame_location_state(graph, to_frame_id, location_id, new_data)


# ═══════════════════════════════════════════════════════════════════════════════
# STORYBOARD GRID BUILDING
# ═══════════════════════════════════════════════════════════════════════════════

MAX_GRID_SIZE = 6
MIN_GRID_SIZE = 2


def is_large_shift(graph: NarrativeGraph, prev_frame_id: str, curr_frame_id: str) -> bool:
    """Detect a major visual shift between two consecutive frames."""
    prev = graph.frames.get(prev_frame_id)
    curr = graph.frames.get(curr_frame_id)
    if not prev or not curr:
        return False

    if prev.beat_id != curr.beat_id:
        return True

    if prev.location_id != curr.location_id:
        return True

    if prev.time_of_day and curr.time_of_day and prev.time_of_day != curr.time_of_day:
        return True

    if _camera_signature(prev) != _camera_signature(curr):
        return True

    if _background_signature(prev) != _background_signature(curr):
        return True

    return False


def _grid_layout(n: int) -> tuple[int, int]:
    """Return (rows, cols) for a grid holding n frames.

    Guidance grids are intentionally small so they remain a continuity aid
    instead of becoming the final frame source.
    """
    if n <= 1:
        return 1, 1
    if n <= 2:
        return 1, 2
    if n <= 4:
        return 2, 2
    return 2, 3


def _visible_cast_signature(graph: NarrativeGraph, frame_id: str) -> tuple[str, ...]:
    return tuple(sorted(
        state.cast_id for state in get_frame_cast_records(graph, frame_id)
        if getattr(getattr(state, "frame_role", None), "value", getattr(state, "frame_role", None)) != "referenced"
    ))


def _prop_signature(graph: NarrativeGraph, frame_id: str) -> tuple[str, ...]:
    states = get_frame_prop_records(graph, frame_id)
    return tuple(sorted(
        f"{state.prop_id}:{state.condition}:{state.holder_cast_id or ''}:{state.visibility}"
        for state in states
    ))


def _dialogue_signature(frame: FrameNode) -> tuple[str, ...]:
    return tuple(frame.dialogue_ids or [])


def _camera_signature(frame: FrameNode) -> tuple[str, ...]:
    comp = frame.composition
    bg = frame.background
    return (
        frame.cinematic_tag.tag or "",
        comp.shot or "",
        comp.angle or "",
        comp.movement or "",
        comp.focus or "",
        bg.camera_facing or "",
    )


def _background_signature(frame: FrameNode) -> tuple[str, ...]:
    bg = frame.background
    env = frame.environment
    atmo = env.atmosphere
    return (
        bg.visible_description or "",
        bg.background_action or "",
        bg.background_sound or "",
        bg.background_music or "",
        env.background_depth or "",
        atmo.weather or "",
        atmo.ambient_motion or "",
        atmo.particles or "",
    )


def _storyboard_break_reason(
    graph: NarrativeGraph,
    prev_frame: FrameNode,
    curr_frame: FrameNode,
) -> Optional[str]:
    if prev_frame.beat_id != curr_frame.beat_id:
        return "scene_break"
    if _dialogue_signature(prev_frame) != _dialogue_signature(curr_frame):
        return "dialogue_turn_change"
    if _visible_cast_signature(graph, prev_frame.frame_id) != _visible_cast_signature(graph, curr_frame.frame_id):
        return "cast_set_change"
    if _prop_signature(graph, prev_frame.frame_id) != _prop_signature(graph, curr_frame.frame_id):
        return "prop_state_change"
    if _camera_signature(prev_frame) != _camera_signature(curr_frame):
        return "camera_shift"
    if _background_signature(prev_frame) != _background_signature(curr_frame):
        return "background_shift"
    if is_large_shift(graph, prev_frame.frame_id, curr_frame.frame_id):
        return "large_shift"
    return None


def _should_flush_storyboard_batch(
    current_batch: list[str],
    break_reason: Optional[str],
) -> bool:
    """Decide whether a batch should flush before appending the next frame.

    Storyboard grids are meant to show short sequential progressions, not
    collapse into one-frame pseudo-storyboards. Soft shifts are tolerated
    until a batch holds at least two frames; hard breaks still flush
    immediately.
    """
    if not current_batch or not break_reason:
        return False

    if break_reason in {"scene_break", "large_shift"}:
        return True

    return len(current_batch) >= MIN_GRID_SIZE


def build_storyboard_grids(graph: NarrativeGraph) -> list[dict[str, Any]]:
    """Partition frame_order into small sequential guidance grids.

    Grids are capped at 6 frames and break early when a new frame changes the
    scene or makes a major continuity jump. Softer beat/cast/camera changes
    are tolerated until the current grid holds at least two frames so
    storyboard guidance remains genuinely sequential instead of degenerating
    into one-frame proxies. Storyboards stay a continuity-planning layer, not
    a final render proxy.

    Clears existing grids and rebuilds from scratch.
    Returns the list of grids created.
    """
    graph.storyboard_grids.clear()
    grids: list[dict[str, Any]] = []

    if not graph.frame_order:
        return grids

    grid_idx = 0
    current_batch: list[str] = []

    def _flush_batch(reason: str) -> None:
        nonlocal grid_idx
        if not current_batch:
            return

        grid_id = f"grid_{grid_idx + 1:02d}"
        rows, cols = _grid_layout(len(current_batch))

        # Gather beat IDs, cast, props. Retired storyboard-guidance payloads
        # stay as raw dicts for compatibility with old project manifests.
        scene_ids: set[str] = set()
        all_cast: set[str] = set()
        all_props: set[str] = set()
        for fid in current_batch:
            frame = graph.frames.get(fid)
            if frame:
                scene_ids.add(frame.beat_id)
                for cs in get_frame_cast_records(graph, fid):
                    if cs.frame_role != "referenced":
                        all_cast.add(cs.cast_id)
                for ps in get_frame_prop_records(graph, fid):
                    all_props.add(ps.prop_id)

        cell_map = {i: fid for i, fid in enumerate(current_batch)}

        grid = {
            "grid_id": grid_id,
            "frame_ids": list(current_batch),
            "frame_count": len(current_batch),
            "rows": rows,
            "cols": cols,
            "scene_ids": sorted(scene_ids),
            "break_reason": reason,
            "cast_present": sorted(all_cast),
            "props_present": sorted(all_props),
            "previous_grid_id": None,
            "next_grid_id": None,
            "storyboard_prompt_path": None,
            "composite_image_path": None,
            "cell_image_dir": None,
            "storyboard_status": "pending",
            "storyboard_history": [],
            "cell_map": cell_map,
            "shot_match_groups": [],
            "shot_matching_status": "pending",
            "provenance": Provenance(
                source_prose_chunk=(
                    f"Auto-built storyboard grid from sequential frames "
                    f"{current_batch[0]} through {current_batch[-1]} "
                    f"({reason})."
                ),
                generated_by="graph_build_grids",
                confidence=1.0,
            ).model_dump(mode="json"),
        }
        graph.storyboard_grids[grid_id] = grid
        grids.append(grid)
        grid_idx += 1

    for fid in graph.frame_order:
        frame = graph.frames.get(fid)
        if not frame:
            continue

        break_reason = None
        if current_batch:
            prev_frame = graph.frames.get(current_batch[-1])
            if prev_frame:
                break_reason = _storyboard_break_reason(graph, prev_frame, frame)

        if len(current_batch) >= MAX_GRID_SIZE:
            _flush_batch("full")
            current_batch = []
        elif _should_flush_storyboard_batch(current_batch, break_reason):
            _flush_batch(break_reason)
            current_batch = []

        current_batch.append(fid)

    _flush_batch("end")

    # Wire previous/next pointers
    grid_ids = [str(g.get("grid_id") or "") for g in grids]
    for i, g in enumerate(grids):
        if i > 0:
            g["previous_grid_id"] = grid_ids[i - 1]
        if i < len(grids) - 1:
            g["next_grid_id"] = grid_ids[i + 1]

    graph.seeded_domains["storyboard_grids"] = True
    return grids


def get_frame_cell_image(graph: NarrativeGraph, frame_id: str) -> str | None:
    """Resolve the grid cell image path for a given frame.

    Finds which grid the frame belongs to and returns the path to the
    split cell image. Checks for frame-ID-named files first ({frame_id}.png),
    then falls back to legacy indexed naming (frame_NNN.png).
    """
    for grid in graph.storyboard_grids.values():
        frame_ids = list(grid.get("frame_ids") or []) if isinstance(grid, dict) else []
        if frame_id in frame_ids:
            cell_image_dir = str(grid.get("cell_image_dir") or "") if isinstance(grid, dict) else ""
            if not cell_image_dir:
                return None
            # Return frame-ID-named cell path (new naming convention)
            return f"{cell_image_dir}/{frame_id}.png"
    return None


def match_shots_in_grid(graph: NarrativeGraph, grid: dict[str, Any]) -> list[dict[str, Any]]:
    """Group frames in a grid by shared shot setup for visual consistency.

    Groups by (cinematic_tag.tag, visible_cast_set, composition.shot, composition.angle).
    Buckets with 2+ frames become raw match-group dictionaries.
    """
    from collections import defaultdict

    buckets: dict[str, list[str]] = defaultdict(list)

    frame_ids = list(grid.get("frame_ids") or [])
    for fid in frame_ids:
        frame = graph.frames.get(fid)
        if not frame:
            continue

        ct_tag = frame.cinematic_tag.tag or ""
        cast_states = get_frame_cast_records(graph, fid)
        visible_cast = tuple(sorted(
            cs.cast_id for cs in cast_states if cs.frame_role != "referenced"
        ))
        shot = frame.composition.shot if frame.composition else ""
        angle = frame.composition.angle if frame.composition else ""

        key = f"{ct_tag}_{shot}_{angle}_{','.join(visible_cast)}"
        buckets[key].append(fid)

    groups: list[dict[str, Any]] = []
    group_idx = 0
    for basis, frame_ids in buckets.items():
        if len(frame_ids) >= 2:
            smg = {
                "group_id": f"smg_{grid.get('grid_id')}_{group_idx:02d}",
                "frame_ids": frame_ids,
                "match_basis": basis,
                "confidence": 1.0,
            }
            groups.append(smg)
            group_idx += 1

    grid["shot_match_groups"] = groups
    grid["shot_matching_status"] = "matched"
    return groups
