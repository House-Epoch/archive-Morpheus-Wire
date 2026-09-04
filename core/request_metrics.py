"""Per-request counters the gateway's request log reports.

The gateway middleware opens a counter set at the start of every request
(`begin_request_metrics`), the code paths that matter increment it
(`note_story_atom_open`), and the middleware reads it back into the
`gateway_request` log line. The store is a ContextVar holding a mutable
dict, so `asyncio.to_thread` workers -- which copy the context -- write into
the same dict the request started with.

Outside a request the var is unset and every helper is a no-op, so pipeline
and worker code can call `note_story_atom_open` unconditionally.
"""
from __future__ import annotations

import contextvars
from typing import Any

_request_metrics_var: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "morpheuswire_request_metrics", default=None
)


def begin_request_metrics() -> contextvars.Token[dict[str, Any] | None]:
    """Start a fresh counter set for the current context. Returns the reset token."""
    return _request_metrics_var.set({"story_atom_opens": 0, "story_atom_open_ms": 0.0})


def end_request_metrics(token: contextvars.Token[dict[str, Any] | None]) -> None:
    _request_metrics_var.reset(token)


def current_request_metrics() -> dict[str, Any] | None:
    return _request_metrics_var.get()


def note_story_atom_open(duration_ms: float) -> None:
    """Record one Story Atom graph open against the current request, if any."""
    metrics = _request_metrics_var.get()
    if metrics is None:
        return
    metrics["story_atom_opens"] = int(metrics.get("story_atom_opens", 0)) + 1
    metrics["story_atom_open_ms"] = float(metrics.get("story_atom_open_ms", 0.0)) + max(
        0.0, float(duration_ms)
    )
