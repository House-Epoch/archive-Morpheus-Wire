"""
core/trace_cache.py - Session-to-trace cache.

STATUS: PLANNED / NOT YET IMPLEMENTED

This module is documented in docs/Architecture/WORKFLOW_LEDGER_OBSERVABILITY.md as the
home for a session-trace cache that maps session_id to trace_id/traceparent.
It does not exist in production yet. The current architecture uses in-process
OpenTelemetry spans plus ad-hoc traceparent forwarding.

Why this file is a stub:
1. SQLite would bottleneck multi-replica deployments because each gateway
   replica would have its own isolated file.
2. Redis is the correct backend, but infra is not provisioned yet.

The public API is intentionally small so callers do not change when Redis
lands:
    async def record_session_trace(session_id, trace_id, traceparent) -> None
    async def lookup_session_trace(session_id) -> dict | None
    async def expire_session_trace(session_id) -> None
"""

from __future__ import annotations

import logging
from typing import Any

_logger = logging.getLogger("core.trace_cache")
_warned_once = False


def _warn_once() -> None:
    global _warned_once
    if not _warned_once:
        _warned_once = True
        _logger.warning(
            "trace_cache is a documented stub (Redis backend not provisioned). "
            "See core/trace_cache.py for the Redis upgrade roadmap."
        )


async def record_session_trace(session_id: str, trace_id: str, traceparent: str) -> None:
    """Map a session ID to its W3C trace context."""
    _warn_once()
    # TODO: implement Redis SETEX after MORPHEUSWIRE_REDIS_URL is available.


async def lookup_session_trace(session_id: str) -> dict[str, Any] | None:
    """Return the trace context for a session, or None if unknown."""
    _warn_once()
    # TODO: implement Redis GET after MORPHEUSWIRE_REDIS_URL is available.
    return None


async def expire_session_trace(session_id: str) -> None:
    """Remove a session from the cache."""
    _warn_once()
    # TODO: implement Redis DEL after MORPHEUSWIRE_REDIS_URL is available.
