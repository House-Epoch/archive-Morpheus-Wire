"""Every gateway request leaves one structured `gateway_request` line.

uvicorn's access log is off, and on 2026-09-04 a session-loss incident could
not be reconstructed server-side because nothing recorded which requests the
browser made or how they ended (2026-09-04 Production Audit, O-1; Gateway
invariant 6). Health, metrics and static asset routes are excluded.
"""
from __future__ import annotations

import logging

import httpx
import pytest

import web.gateway_app as web_gateway


def _request_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if getattr(record, "event", None) == "gateway_request"]


@web_gateway.app.get("/test/request-log")
async def _test_request_log_endpoint():
    return {"ok": True}


async def test_auth_config_request_is_logged_with_route_status_and_timing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    transport = httpx.ASGITransport(app=web_gateway.app)
    with caplog.at_level(logging.INFO):
        async with httpx.AsyncClient(transport=transport, base_url="http://gateway.test") as client:
            response = await client.get("/test/request-log", headers={"x-correlation-id": "client-claim"})

    assert response.status_code == 200
    records = _request_records(caplog)
    assert len(records) == 1
    fields = getattr(records[0], "fields", {})
    assert fields["method"] == "GET"
    assert fields["route"] == "/{full_path:path}"
    assert fields["path"] == "/test/request-log"
    assert fields["status_code"] == 200
    assert isinstance(fields["duration_ms"], float)
    assert fields["duration_ms"] >= 0.0
    assert fields["story_atom_opens"] == 0
    # The server-owned cid is logged and echoed; the client's claim never wins.
    assert fields["correlation_id"] == response.headers["x-correlation-id"]
    assert fields["correlation_id"] != "client-claim"


@pytest.mark.parametrize("path", ["/ready", "/health", "/healthz", "/metrics", "/version"])
async def test_health_and_metrics_routes_are_not_logged(
    caplog: pytest.LogCaptureFixture, path: str
) -> None:
    transport = httpx.ASGITransport(app=web_gateway.app)
    with caplog.at_level(logging.INFO):
        async with httpx.AsyncClient(transport=transport, base_url="http://gateway.test") as client:
            await client.get(path)

    assert _request_records(caplog) == []


def test_request_log_skip_list_covers_static_assets() -> None:
    assert web_gateway.request_log_wanted("/assets/index-abc123.js") is False
    assert web_gateway.request_log_wanted("/ready") is False
    assert web_gateway.request_log_wanted("/bridge/projects") is True
    assert web_gateway.request_log_wanted("/auth/bootstrap") is True
