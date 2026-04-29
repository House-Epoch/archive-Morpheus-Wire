"""
runtime/trace_cache.py — Session-to-Trace Cache
===============================================

**STATUS: PLANNED / NOT YET IMPLEMENTED**

This module is documented in ``AGENT_READ_HERE_FIRST/OBSERVABILITY.md`` as the
home for a session-trace cache that maps ``session_id → (trace_id, traceparent)``.
It does **not** exist in production yet. The current architecture uses
in-process OpenTelemetry spans + ad-hoc traceparent forwarding (see
``workers/supabase_pipeline_worker.py`` and ``graph/api.py``).

Why this file is a stub
-----------------------
1. **SQLite bottleneck on multi-replica deployments.**
   The originally-planned SQLite-backed cache (``runtime/trace_cache.db``)
   works fine for a single gateway instance, but breaks on Railway when
   multiple web-gateway replicas run concurrently — each replica would have
   its own isolated SQLite file and cache misses would dominate.

2. **Redis is the correct backend, but infra is not provisioned yet.**
   A Redis-backed implementation (via ``redis-py``) is the follow-up ticket.
   The public API will remain identical so callers don't change.

Planned public API
------------------

.. code-block:: python

    async def record_session_trace(session_id: str, trace_id: str, traceparent: str) -> None: ...
    async def lookup_session_trace(session_id: str) -> dict | None: ...
    async def expire_session_trace(session_id: str) -> None: ...

Redis upgrade path (Phase-2)
----------------------------
1. Provision Redis (Railway add-on or external) and expose
   ``MORPHEUSWIRE_REDIS_URL``.
2. Swap the SQLite stub below for a ``redis-py`` client with the same
   public API.
3. Stand up an OTel collector that the gateway and worker both export to
   via ``OTEL_EXPORTER_OTLP_ENDPOINT``. Once live, the existing exporter
   wiring in ``observability.otel_setup`` will ship spans automatically.

Until that ticket lands, in-process spans + the local traceparent
forwarding in ``workers/supabase_pipeline_worker.py`` are sufficient for
single-instance Railway deployments.

@AI_STATUS:PLANNED
@AI_REASONING: Operational risk #4 from 2026-04-29 audit — documenting the
SQLite bottleneck instead of shipping a broken multi-replica cache.
"""

from __future__ import annotations

import logging
from typing import Any

_logger = logging.getLogger("runtime.trace_cache")

# Placeholder implementation — logs a warning on first use so operators know
# the cache is not yet backed by persistent storage.
_warned_once = False


def _warn_once() -> None:
    global _warned_once
    if not _warned_once:
        _warned_once = True
        _logger.warning(
            "trace_cache is a documented stub (SQLite bottleneck). "
            "See runtime/trace_cache.py for the Redis upgrade roadmap."
        )


async def record_session_trace(session_id: str, trace_id: str, traceparent: str) -> None:
    """Map a session ID to its W3C trace context."""
    _warn_once()
    # TODO: implement Redis SETEX after MORPHEUSWIRE_REDIS_URL is available


async def lookup_session_trace(session_id: str) -> dict[str, Any] | None:
    """Return the trace context for a session, or None if unknown."""
    _warn_once()
    # TODO: implement Redis GET after MORPHEUSWIRE_REDIS_URL is available
    return None


async def expire_session_trace(session_id: str) -> None:
    """Remove a session from the cache."""
    _warn_once()
    # TODO: implement Redis DEL after MORPHEUSWIRE_REDIS_URL is available
