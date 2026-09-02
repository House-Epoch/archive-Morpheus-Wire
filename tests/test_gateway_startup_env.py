from __future__ import annotations

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

import web.gateway_app as web_gateway

OPT_IN = web_gateway.ALLOW_UNCONFIGURED_SUPABASE_ENV


def test_require_env_exits_when_value_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(OPT_IN, raising=False)
    with pytest.raises(SystemExit):
        web_gateway._require_env("SUPABASE_URL", "")


def test_require_env_passes_when_value_present(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(OPT_IN, raising=False)
    web_gateway._require_env("SUPABASE_URL", "https://example.supabase.co")


def test_require_env_tolerates_missing_value_with_opt_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(OPT_IN, "1")
    web_gateway._require_env("SUPABASE_URL", "")


def test_opt_in_rejects_non_truthy_values(monkeypatch: pytest.MonkeyPatch) -> None:
    for value in ("", "0", "false", "off", "maybe"):
        monkeypatch.setenv(OPT_IN, value)
        assert web_gateway.allow_unconfigured_supabase() is False
        with pytest.raises(SystemExit):
            web_gateway._require_env("SUPABASE_ANON_KEY", "")


def test_gateway_boots_without_supabase_when_opted_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """Mirror the CI package-smoke step: no Supabase secrets, real lifespan."""
    for name in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(web_gateway, "SUPABASE_URL", "")
    monkeypatch.setattr(web_gateway, "SUPABASE_ANON_KEY", "")
    monkeypatch.setattr(web_gateway, "SUPABASE_SERVICE_ROLE_KEY", "")
    monkeypatch.setattr(web_gateway, "PROJECTS_ROOT", tmp_path / "projects")
    monkeypatch.setenv(OPT_IN, "1")
    monkeypatch.setenv("MORPHEUSWIRE_ENABLE_PACKAGE_SMOKE", "1")

    # TestClient as a context manager runs the startup/shutdown hooks, which is
    # exactly where the unguarded gateway used to sys.exit(1).
    with TestClient(web_gateway.app) as client:
        health = client.get("/healthz")
        assert health.status_code == 200
        body = health.json()
        assert body["ok"] is True
        assert body["supabaseConfigured"] is False

        smoke = client.get("/api/dev/storyatom-package-smoke")
        assert smoke.status_code == 200, smoke.text[:300]
        payload = smoke.json()
        assert payload["packageCount"] == 328
        assert payload["providerCalls"] == 0
        assert payload["billingWrites"] == 0
        assert payload["mediaExecution"] == "disabled"
        assert isinstance(payload["snapshots"], list) and payload["snapshots"]
        assert json.dumps(payload)  # serialisable end to end


def test_gateway_startup_still_exits_without_opt_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(OPT_IN, raising=False)
    monkeypatch.setattr(web_gateway, "SUPABASE_URL", "")
    monkeypatch.setattr(web_gateway, "SUPABASE_ANON_KEY", "")
    monkeypatch.setattr(web_gateway, "SUPABASE_SERVICE_ROLE_KEY", "")
    # Call the hook directly: TestClient's lifespan runner wraps SystemExit
    # in a BaseExceptionGroup, which hides the exit code we care about.
    with pytest.raises(SystemExit):
        asyncio.run(web_gateway.startup_event())


def test_package_smoke_walkthrough_is_built_once_per_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The frozen walkthrough costs tens of seconds to plan; CI warms it once."""
    calls: list[str] = []

    def fake_build(fixture, state_path, *, scope):
        calls.append(scope)
        return {"packageCount": 328, "providerCalls": 0, "billingWrites": 0}

    monkeypatch.setattr(web_gateway, "_build_frozen_package_smoke_payload", fake_build)
    monkeypatch.setattr(web_gateway, "_PACKAGE_SMOKE_CACHE", {})
    monkeypatch.setenv("MORPHEUSWIRE_ENABLE_PACKAGE_SMOKE", "1")

    client = TestClient(web_gateway.app)
    first = client.get("/api/dev/storyatom-package-smoke")
    second = client.get("/api/dev/storyatom-package-smoke")
    assert first.status_code == 200 and second.status_code == 200
    assert first.json() == second.json()
    assert calls == ["short-film"]


def test_package_smoke_walkthrough_hidden_without_opt_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_ENABLE_PACKAGE_SMOKE", raising=False)
    monkeypatch.setattr(web_gateway, "_PACKAGE_SMOKE_CACHE", {})
    assert TestClient(web_gateway.app).get("/api/dev/storyatom-package-smoke").status_code == 404
