"""The localhost-only dev auth door must stay shut unless all three locks open.

`auth_enabled()` is all-or-nothing, so before this the Studio UI could not be
exercised locally without signing a real account against the shared Supabase —
which put local UI work on production data and required a human to type a
password for every automated check.

These tests exist for the failure mode that matters: the door opening somewhere
it should not. Each lock is asserted independently, because a bug that closes
two of three still ships an authentication bypass.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import HTTPException

from web.auth_middleware import (
    AuthMiddlewareDependencies,
    local_dev_auth_enabled,
    local_dev_user,
    require_authenticated_user,
)

_PRODUCTION_MARKERS = (
    "RAILWAY_ENVIRONMENT",
    "RAILWAY_PROJECT_ID",
    "RAILWAY_SERVICE_ID",
    "KUBERNETES_SERVICE_HOST",
    "FLY_APP_NAME",
)


class _Client:
    def __init__(self, host: str) -> None:
        self.host = host


class _State:
    pass


class _Request:
    def __init__(self, host: str = "127.0.0.1") -> None:
        self.client = _Client(host)
        self.headers: dict[str, str] = {}
        self.query_params: dict[str, str] = {}
        self.state = _State()


def _deps(**overrides: Any) -> AuthMiddlewareDependencies:
    base: dict[str, Any] = {
        "auth_enabled": lambda: True,
        "supabase_url": "https://example.supabase.co",
        "supabase_anon_key": "anon",
        "supabase_service_role_key": "service",
        "get_http_client": lambda: pytest.fail("no HTTP call expected"),
        "normalize_email": lambda value: (value or "").strip().lower(),
        "gateway_log": lambda *args, **kwargs: None,
    }
    base.update(overrides)
    return AuthMiddlewareDependencies(**base)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start every test with all three locks in their default (closed) state."""
    monkeypatch.delenv("MORPHEUSWIRE_LOCAL_DEV_AUTH", raising=False)
    for marker in _PRODUCTION_MARKERS:
        monkeypatch.delenv(marker, raising=False)


# ── lock 1: the flag ──────────────────────────────────────────────────────


def test_door_is_shut_by_default() -> None:
    assert local_dev_auth_enabled() is False
    assert local_dev_user(_Request()) is None


@pytest.mark.parametrize("value", ["0", "false", "no", "off", "", "maybe"])
def test_only_explicit_truthy_values_open_the_flag(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_DEV_AUTH", value)
    assert local_dev_auth_enabled() is False


@pytest.mark.parametrize("value", ["1", "true", "yes", "on", "TRUE", " On "])
def test_truthy_values_open_the_flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_DEV_AUTH", value)
    assert local_dev_auth_enabled() is True


# ── lock 2: loopback only ─────────────────────────────────────────────────


@pytest.mark.parametrize("host", ["127.0.0.1", "::1", "localhost", "::ffff:127.0.0.1"])
def test_loopback_hosts_are_admitted(monkeypatch: pytest.MonkeyPatch, host: str) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_DEV_AUTH", "1")
    user = local_dev_user(_Request(host))
    assert user is not None and user["id"]


@pytest.mark.parametrize(
    "host",
    ["10.0.0.5", "192.168.1.20", "203.0.113.7", "", "example.com", "127.0.0.1.evil.com"],
)
def test_non_loopback_hosts_are_refused_even_with_the_flag_on(
    monkeypatch: pytest.MonkeyPatch, host: str
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_DEV_AUTH", "1")
    # The whole point: a deployed instance sees real client addresses here, so
    # this is the lock that makes the flag unexploitable from the internet.
    assert local_dev_user(_Request(host)) is None


# ── lock 3: never in a deployed environment ───────────────────────────────


@pytest.mark.parametrize("marker", _PRODUCTION_MARKERS)
def test_production_markers_override_the_flag(
    monkeypatch: pytest.MonkeyPatch, marker: str
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_DEV_AUTH", "1")
    monkeypatch.setenv(marker, "production")
    # Belt and braces: even a loopback request (a sidecar calling the gateway
    # inside the same pod) must not get in on a deployed host.
    assert local_dev_auth_enabled() is False
    assert local_dev_user(_Request("127.0.0.1")) is None


# ── integration with the real dependency ──────────────────────────────────


@pytest.mark.anyio
async def test_require_authenticated_user_grants_the_local_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_LOCAL_DEV_AUTH", "1")
    request = _Request()

    user = await require_authenticated_user(request, deps=_deps())

    assert user["id"] == "00000000-0000-4000-8000-000000000001"
    # get_http_client would fail the test if called, proving Supabase is not
    # consulted on this path.
    assert request.state.auth_user["id"] == user["id"]


@pytest.mark.anyio
async def test_require_authenticated_user_still_401s_when_the_door_is_shut() -> None:
    async def _no_user(token: Any, *, deps: Any) -> None:
        return None

    import web.auth_middleware as auth_middleware

    original = auth_middleware.fetch_supabase_user
    auth_middleware.fetch_supabase_user = _no_user  # type: ignore[assignment]
    try:
        with pytest.raises(HTTPException) as excinfo:
            await require_authenticated_user(_Request(), deps=_deps())
    finally:
        auth_middleware.fetch_supabase_user = original  # type: ignore[assignment]

    assert excinfo.value.status_code == 401


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
