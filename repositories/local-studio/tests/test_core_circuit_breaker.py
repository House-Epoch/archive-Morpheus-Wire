from __future__ import annotations

import asyncio

import pytest

from core import circuit_breaker
from core.circuit_breaker import CircuitBreaker, CircuitBreakerOpenError, get_breaker


def test_circuit_breaker_opens_and_fails_fast_after_threshold() -> None:
    opened: list[str] = []
    breaker = CircuitBreaker(
        "test.service",
        failure_threshold=2,
        window_seconds=60.0,
        open_seconds=30.0,
    )
    breaker.on_open(opened.append)

    async def _exercise() -> None:
        async def fail() -> None:
            raise RuntimeError("downstream failed")

        with pytest.raises(RuntimeError):
            await breaker.guard(fail)
        with pytest.raises(RuntimeError):
            await breaker.guard(fail)
        assert breaker.state == "open"

        with pytest.raises(CircuitBreakerOpenError) as exc_info:
            await breaker.guard(lambda: asyncio.sleep(0))
        assert exc_info.value.name == "test.service"
        assert exc_info.value.remaining_seconds > 0

    asyncio.run(_exercise())
    assert opened == ["test.service"]


def test_circuit_breaker_half_open_success_closes() -> None:
    closed: list[str] = []
    breaker = CircuitBreaker(
        "test.recovery",
        failure_threshold=1,
        window_seconds=60.0,
        open_seconds=30.0,
    )
    breaker.on_close(closed.append)

    async def _exercise() -> None:
        async def fail() -> None:
            raise RuntimeError("downstream failed")

        with pytest.raises(RuntimeError):
            await breaker.guard(fail)
        assert breaker.state == "open"

        breaker._opened_at -= breaker.open_seconds + 1.0
        result = await breaker.guard(lambda: asyncio.sleep(0, result="ok"))

        assert result == "ok"
        assert breaker.state == "closed"

    asyncio.run(_exercise())
    assert closed == ["test.recovery"]


def test_get_breaker_returns_process_singleton() -> None:
    circuit_breaker._registry.clear()

    first = get_breaker("singleton", failure_threshold=3)
    second = get_breaker("singleton", failure_threshold=99)

    assert second is first
    assert second.failure_threshold == 3
