"""Small in-process sliding-window rate limiter.

Used for the unauthenticated endpoints a browser can hit before sign-in
(`/auth/lookup`), where the cost of one call is a GoTrue admin round trip
and the risk is account enumeration (2026-09-04 Production Audit, A-3).
Per-process state is enough here: each gateway replica limits its own
share, and the aim is to blunt a scripted loop, not to meter customers.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Deque


class SlidingWindowLimiter:
    def __init__(self, *, limit: int, window_seconds: float, max_keys: int = 10_000) -> None:
        if limit < 1:
            raise ValueError("limit must be >= 1")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be > 0")
        self.limit = int(limit)
        self.window_seconds = float(window_seconds)
        self.max_keys = int(max_keys)
        self._hits: dict[str, Deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str, *, now: float | None = None) -> tuple[bool, float]:
        """Record one hit for ``key``.

        Returns ``(allowed, retry_after_seconds)``. ``retry_after_seconds`` is
        0 when allowed, otherwise the time until the oldest hit in the window
        expires.
        """
        moment = time.monotonic() if now is None else float(now)
        floor = moment - self.window_seconds
        with self._lock:
            hits = self._hits.get(key)
            if hits is None:
                if len(self._hits) >= self.max_keys:
                    self._evict(floor)
                hits = deque()
                self._hits[key] = hits
            while hits and hits[0] <= floor:
                hits.popleft()
            if len(hits) >= self.limit:
                return False, max(0.0, hits[0] - floor)
            hits.append(moment)
            return True, 0.0

    def _evict(self, floor: float) -> None:
        stale = [key for key, hits in self._hits.items() if not hits or hits[-1] <= floor]
        for key in stale:
            self._hits.pop(key, None)
        if len(self._hits) >= self.max_keys:
            # Still full of live keys: drop the oldest-touched half.
            ordered = sorted(self._hits.items(), key=lambda item: item[1][-1] if item[1] else 0.0)
            for key, _hits in ordered[: len(ordered) // 2]:
                self._hits.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


def client_ip_from_headers(headers: dict[str, str] | None, fallback: str | None) -> str:
    """First hop of X-Forwarded-For (Railway's proxy sets it), else the socket peer."""
    forwarded = ""
    if headers:
        forwarded = str(headers.get("x-forwarded-for") or headers.get("X-Forwarded-For") or "")
    if forwarded:
        first = forwarded.split(",", 1)[0].strip()
        if first:
            return first
    return (fallback or "unknown").strip() or "unknown"
