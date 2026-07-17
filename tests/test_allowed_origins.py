"""CORS allowed-origins resolution for the gateway and sidecar.

Regression coverage for the 2026-07-16 dev-deployment incident: the
SCREENWIRE_*→MORPHEUSWIRE_* callsite migration (8d07a2f3) dropped the legacy
env name without a fallback, so Railway services still configured with
SCREENWIRE_ALLOWED_ORIGINS fell back to the built-in defaults and rejected
CORS preflights from their own public origin (web-dev-7e7d returned 400 for
Origin: web-dev-7e7d while allowing the production origin).
"""

from __future__ import annotations

import pytest

from web import gateway_app, sidecar_app


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "MORPHEUSWIRE_ALLOWED_ORIGINS",
        "SCREENWIRE_ALLOWED_ORIGINS",
        "RAILWAY_PUBLIC_DOMAIN",
    ):
        monkeypatch.delenv(name, raising=False)


def test_gateway_prefers_new_env_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_ALLOWED_ORIGINS", "https://a.example, https://b.example")
    monkeypatch.setenv("SCREENWIRE_ALLOWED_ORIGINS", "https://legacy.example")
    assert gateway_app._parse_allowed_origins() == ["https://a.example", "https://b.example"]


def test_gateway_falls_back_to_legacy_env_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCREENWIRE_ALLOWED_ORIGINS", "https://legacy.example")
    assert gateway_app._parse_allowed_origins() == ["https://legacy.example"]


def test_gateway_appends_railway_public_domain_self_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "web-dev-b222.up.railway.app")
    origins = gateway_app._parse_allowed_origins()
    assert "https://web-dev-b222.up.railway.app" in origins
    # Defaults are still present.
    assert "https://app.morpheuswire.io" in origins


def test_gateway_self_origin_not_duplicated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_ALLOWED_ORIGINS", "https://web-dev-b222.up.railway.app")
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "web-dev-b222.up.railway.app")
    origins = gateway_app._parse_allowed_origins()
    assert origins.count("https://web-dev-b222.up.railway.app") == 1


def test_gateway_normalizes_trailing_slashes_and_dedupes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "MORPHEUSWIRE_ALLOWED_ORIGINS",
        "https://foo.example/, https://foo.example, https://bar.example/",
    )
    assert gateway_app._parse_allowed_origins() == [
        "https://foo.example",
        "https://bar.example",
    ]


def test_sidecar_normalizes_trailing_slashes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_ALLOWED_ORIGINS", "https://foo.example/")
    assert sidecar_app._parse_allowed_origins() == ["https://foo.example"]


def test_sidecar_falls_back_to_legacy_env_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCREENWIRE_ALLOWED_ORIGINS", "https://legacy.example")
    assert sidecar_app._parse_allowed_origins() == ["https://legacy.example"]


def test_sidecar_appends_railway_public_domain_self_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "web-dev-b222.up.railway.app")
    assert "https://web-dev-b222.up.railway.app" in sidecar_app._parse_allowed_origins()
