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
import time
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


def note_span(name: str, duration_ms: float) -> None:
    """Add ``duration_ms`` to the named phase of the current request, if any.

    Spans are the request log's answer to "where did the seconds go": a
    workspace read on 2026-09-04 took 3-8 s while its graph opens summed to
    100-250 ms, so the opens were not the cost and only a per-phase breakdown
    could name it. Repeated spans accumulate.
    """
    metrics = _request_metrics_var.get()
    if metrics is None:
        return
    spans = metrics.setdefault("spans", {})
    key = str(name or "").strip() or "unnamed"
    spans[key] = round(float(spans.get(key, 0.0)) + max(0.0, float(duration_ms)), 1)


class time_span:
    """``with time_span("phase"):`` records the block's wall time as a span."""

    __slots__ = ("_name", "_started")

    def __init__(self, name: str) -> None:
        self._name = name
        self._started = 0.0

    def __enter__(self) -> "time_span":
        self._started = time.perf_counter()
        return self

    def __exit__(self, *_exc: Any) -> None:
        note_span(self._name, (time.perf_counter() - self._started) * 1000.0)
