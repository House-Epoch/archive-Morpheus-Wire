from __future__ import annotations

import asyncio

import httpx
import pytest
from fastapi import HTTPException

from web import gateway_app


class _PoolExhaustedClient:
    async def get(self, *_args, **_kwargs):
        raise httpx.PoolTimeout("busy")


def test_frontend_supabase_pool_timeout_is_a_retryable_503(monkeypatch):
    monkeypatch.setattr(gateway_app, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(gateway_app, "SUPABASE_ANON_KEY", "anon")
    monkeypatch.setattr(gateway_app, "SUPABASE_SERVICE_ROLE_KEY", "service")
    monkeypatch.setattr(
        gateway_app,
        "get_supabase_http_client",
        lambda: _PoolExhaustedClient(),
    )

    with pytest.raises(HTTPException) as captured:
        asyncio.run(gateway_app.supabase_rest_select("access_grants", {"limit": "1"}))

    assert captured.value.status_code == 503
    assert captured.value.headers["retry-after"] == "1"
    assert "Internal server error" not in str(captured.value.detail)


def test_readiness_uses_the_isolated_supabase_pool(monkeypatch):
    isolated_client = object()
    monkeypatch.setattr(
        gateway_app,
        "get_supabase_http_client",
        lambda: isolated_client,
    )

    dependencies = gateway_app._gateway_health_dependencies()

    assert dependencies.get_http_client() is isolated_client
