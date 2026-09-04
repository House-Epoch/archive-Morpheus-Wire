from __future__ import annotations

from core.rate_limit import SlidingWindowLimiter, client_ip_from_headers


def test_limiter_allows_up_to_limit_then_refuses_with_retry_after() -> None:
    limiter = SlidingWindowLimiter(limit=3, window_seconds=60)
    assert limiter.check("ip", now=100.0) == (True, 0.0)
    assert limiter.check("ip", now=110.0) == (True, 0.0)
    assert limiter.check("ip", now=120.0) == (True, 0.0)
    allowed, retry_after = limiter.check("ip", now=130.0)
    assert allowed is False
    # The oldest hit (t=100) leaves the window at t=160: 30 s from now.
    assert retry_after == 30.0
    # Another key is independent.
    assert limiter.check("other", now=130.0) == (True, 0.0)


def test_limiter_forgets_hits_outside_the_window() -> None:
    limiter = SlidingWindowLimiter(limit=1, window_seconds=10)
    assert limiter.check("ip", now=0.0)[0] is True
    assert limiter.check("ip", now=5.0)[0] is False
    assert limiter.check("ip", now=10.5)[0] is True


def test_limiter_bounds_its_key_table() -> None:
    limiter = SlidingWindowLimiter(limit=1, window_seconds=10, max_keys=4)
    for i in range(4):
        limiter.check(f"k{i}", now=float(i))
    # A fifth key evicts stale entries first (k0..k3 all still live at t=3),
    # then drops the oldest half rather than growing without bound.
    limiter.check("k4", now=3.0)
    assert len(limiter._hits) <= 4


def test_client_ip_prefers_first_forwarded_hop() -> None:
    assert client_ip_from_headers({"x-forwarded-for": "203.0.113.9, 10.0.0.1"}, "10.0.0.2") == "203.0.113.9"
    assert client_ip_from_headers({}, "10.0.0.2") == "10.0.0.2"
    assert client_ip_from_headers(None, None) == "unknown"


def test_lookup_routes_refuse_a_scripted_loop_with_429() -> None:
    from types import SimpleNamespace

    from fastapi import HTTPException

    from web.routes.gateway_auth import enforce_lookup_rate_limit

    limiter = SlidingWindowLimiter(limit=2, window_seconds=60)
    request = SimpleNamespace(headers={"x-forwarded-for": "198.51.100.7"}, client=SimpleNamespace(host="10.0.0.1"))

    enforce_lookup_rate_limit(request, limiter=limiter)  # type: ignore[arg-type]
    enforce_lookup_rate_limit(request, limiter=limiter)  # type: ignore[arg-type]
    try:
        enforce_lookup_rate_limit(request, limiter=limiter)  # type: ignore[arg-type]
    except HTTPException as exc:
        assert exc.status_code == 429
        assert exc.detail == "too_many_lookups"
        assert int(exc.headers["Retry-After"]) >= 1
    else:
        raise AssertionError("third lookup from one address should be refused")

    # A different address is unaffected.
    other = SimpleNamespace(headers={}, client=SimpleNamespace(host="10.0.0.2"))
    enforce_lookup_rate_limit(other, limiter=limiter)  # type: ignore[arg-type]
