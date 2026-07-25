"""Minimal async circuit breaker.

The concurrency contract is documented in docs/Architecture/README.md. Purpose: when
a downstream (xAI, Replicate, Supabase REST) is failing at a sustained
rate, stop hammering it with retries — fail fast for a cool-down window,
then cautiously probe.

State machine:
  closed    — calls flow through; failures recorded in a sliding window.
  open      — every call fails fast with CircuitBreakerOpenError for
              `open_seconds`; no downstream traffic.
  half_open — one probe call allowed. Success → closed. Failure →
              back to open.

Usage:
    xai_breaker = CircuitBreaker(
        name="xai.chat",
        failure_threshold=10,
        window_seconds=60,
        open_seconds=30,
    )

    async def call():
        return await some_xai_call(...)

    try:
        result = await xai_breaker.guard(call)
    except CircuitBreakerOpenError:
        # fall back to cached / skip / user-visible warning
        ...

The breaker is intentionally tiny — one file, no deps beyond stdlib.
Shared across a process (use `get_breaker(name)` below for the
process-wide registry). Breaker state is per-worker; coordinating it
across Railway worker replicas would require Supabase-backed state and
is NOT part of this module.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from typing import Awaitable, Callable, Dict, TypeVar

T = TypeVar("T")

_logger = logging.getLogger("core.circuit_breaker")


class CircuitBreakerOpenError(Exception):
    """Raised when a call is rejected because the breaker is open."""

    def __init__(self, name: str, remaining_seconds: float) -> None:
        self.name = name
        self.remaining_seconds = remaining_seconds
        super().__init__(
            f"Circuit breaker '{name}' is open for ~{remaining_seconds:.1f}s"
        )


class CircuitBreaker:
    def __init__(
        self,
        name: str,
        *,
        failure_threshold: int = 10,
        window_seconds: float = 60.0,
        open_seconds: float = 30.0,
    ) -> None:
        self.name = name
        self.failure_threshold = failure_threshold
        self.window_seconds = window_seconds
        self.open_seconds = open_seconds
        self._base_failure_threshold = failure_threshold
        self._base_open_seconds = open_seconds
        self._failures: deque[float] = deque()
        self._latencies: deque[tuple[float, float, bool]] = deque()
        self._state: str = "closed"
        self._opened_at: float = 0.0
        self._lock = asyncio.Lock()
        self._on_open_listeners: list[Callable[[str], None]] = []
        self._on_close_listeners: list[Callable[[str], None]] = []

    def on_open(self, listener: Callable[[str], None]) -> None:
        self._on_open_listeners.append(listener)

    def on_close(self, listener: Callable[[str], None]) -> None:
        self._on_close_listeners.append(listener)

    @property
    def state(self) -> str:
        return self._state

    async def guard(self, call: Callable[[], Awaitable[T]]) -> T:
        """Run `call()` under breaker protection.

        Raises CircuitBreakerOpenError when the breaker is open and
        still within its cooldown window. Otherwise propagates the
        callable's result or exception as-is.
        """
        async with self._lock:
            now = time.monotonic()
            self._prune_failures(now)
            if self._state == "open":
                if now - self._opened_at >= self.open_seconds:
                    # Transition to half_open — single probe allowed.
                    self._state = "half_open"
                else:
                    remaining = self.open_seconds - (now - self._opened_at)
                    raise CircuitBreakerOpenError(self.name, remaining)

        started = time.monotonic()
        try:
            result = await call()
        except Exception:
            self._record_latency(time.monotonic() - started, success=False)
            await self._record_failure()
            raise
        else:
            self._record_latency(time.monotonic() - started, success=True)
            await self._record_success()
            return result

    def _prune_failures(self, now: float) -> None:
        while self._failures and now - self._failures[0] > self.window_seconds:
            self._failures.popleft()

    def _record_latency(self, seconds: float, *, success: bool) -> None:
        now = time.monotonic()
        self._latencies.append((now, max(seconds, 0.0), bool(success)))
        self._prune_latencies(now)

    def _prune_latencies(self, now: float) -> None:
        while self._latencies and now - self._latencies[0][0] > self.window_seconds:
            self._latencies.popleft()

    def get_latency_stats(self) -> dict[str, float]:
        """Return avg/p50/p99/error_rate stats over the breaker window."""
        now = time.monotonic()
        self._prune_latencies(now)
        samples = list(self._latencies)
        if not samples:
            return {
                "count": 0,
                "avg_latency_ms": 0.0,
                "p50_latency_ms": 0.0,
                "p99_latency_ms": 0.0,
                "error_rate_60s": 0.0,
            }
        latencies = sorted(sample[1] * 1000.0 for sample in samples)
        failures = sum(1 for _, _, success in samples if not success)

        def _percentile(pct: float) -> float:
            if not latencies:
                return 0.0
            idx = min(len(latencies) - 1, max(0, round((len(latencies) - 1) * pct)))
            return latencies[idx]

        return {
            "count": float(len(samples)),
            "avg_latency_ms": sum(latencies) / len(latencies),
            "p50_latency_ms": _percentile(0.50),
            "p99_latency_ms": _percentile(0.99),
            "error_rate_60s": failures / max(len(samples), 1),
        }

    @property
    def failure_count(self) -> int:
        now = time.monotonic()
        self._prune_failures(now)
        return len(self._failures)

    def apply_health_modulation(
        self,
        *,
        failure_threshold: int | None = None,
        open_seconds: float | None = None,
        preemptive_open: bool = False,
    ) -> None:
        """Apply cross-worker health recommendations to this local breaker."""
        if failure_threshold is None:
            self.failure_threshold = self._base_failure_threshold
        else:
            self.failure_threshold = max(1, int(failure_threshold))
        if open_seconds is None:
            self.open_seconds = self._base_open_seconds
        else:
            self.open_seconds = max(1.0, float(open_seconds))
        if preemptive_open and self._state != "open":
            self._state = "open"
            self._opened_at = time.monotonic()
            self._failures.clear()
            self._fire_open()

    async def _record_failure(self) -> None:
        async with self._lock:
            now = time.monotonic()
            self._prune_failures(now)
            self._failures.append(now)
            if self._state == "half_open":
                self._state = "open"
                self._opened_at = now
                self._failures.clear()
                self._fire_open()
            elif (
                self._state == "closed"
                and len(self._failures) >= self.failure_threshold
            ):
                self._state = "open"
                self._opened_at = now
                self._failures.clear()
                self._fire_open()

    async def _record_success(self) -> None:
        async with self._lock:
            if self._state == "half_open":
                self._state = "closed"
                self._failures.clear()
                self._fire_close()

    def _fire_open(self) -> None:
        for listener in self._on_open_listeners:
            try:
                listener(self.name)
            except Exception as _exc:
                _logger.warning("Circuit breaker open listener failed: %s", _exc, exc_info=True)

    def _fire_close(self) -> None:
        for listener in self._on_close_listeners:
            try:
                listener(self.name)
            except Exception as _exc:
                _logger.warning("Circuit breaker close listener failed: %s", _exc, exc_info=True)


# Process-wide registry so breakers are singletons per-name without
# passing them around explicitly.
_registry: Dict[str, CircuitBreaker] = {}
_registry_lock = asyncio.Lock()


def get_breaker(
    name: str,
    *,
    failure_threshold: int = 10,
    window_seconds: float = 60.0,
    open_seconds: float = 30.0,
) -> CircuitBreaker:
    """Return the singleton breaker for `name`, creating it on first use."""
    existing = _registry.get(name)
    if existing is not None:
        return existing
    breaker = CircuitBreaker(
        name,
        failure_threshold=failure_threshold,
        window_seconds=window_seconds,
        open_seconds=open_seconds,
    )
    _registry[name] = breaker
    # Wire webhook alerts at creation so breakers born in ANY process (the
    # worker owns the real Replicate/xAI breakers; the gateway registry is
    # usually empty) alert on open/close. Fail-open and idempotent — the
    # gateway's startup sweep may attach again harmlessly.
    try:
        import os

        from core.alerts import register_circuit_breaker_alerts

        register_circuit_breaker_alerts(
            breaker,
            service_origin=os.getenv("MORPHEUSWIRE_SERVICE_ROLE") or "worker",
        )
    except Exception:  # pragma: no cover - alerting must never block creation
        pass
    return breaker


def snapshot_breaker_states() -> dict[str, str]:
    """Read-only {name: state} view of every breaker in this process.

    Health/observability endpoints use this to report the calling
    process's own breakers (e.g. the gateway's "xai.chat") without
    reaching into the private registry.
    """
    return {name: breaker.state for name, breaker in _registry.items()}
