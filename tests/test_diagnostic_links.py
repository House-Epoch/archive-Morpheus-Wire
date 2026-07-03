"""Tests for Error Diagnostic Report Links (EDRL).

Covers the pure helpers (signature, context aggregation, Markdown rendering)
and the public, unauthenticated fetch route (status/expiry/format/rate-limit),
which is the security-sensitive surface. The authenticated admin generate/revoke
endpoints are exercised at the routing level (they require Supabase + auth for a
full functional test).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from web import admin_console_api
from web.admin_console import diagnostics
from web.routes import gateway_diagnostics


def _events() -> list[dict]:
    return [
        {
            "id": "1",
            "project_id": "p1",
            "event": "render",
            "level": "error",
            "phase": "compose",
            "message": "Request timed out after 30s",
            "error_type": "TimeoutError",
            "details": {"file": "core/render.py", "function": "do_render"},
            "created_at": "2026-05-20T10:00:00Z",
            "resolved_at": None,
            "repeat_count": 5,
            "last_seen_at": "2026-05-25T10:00:00Z",
        },
        {
            "id": "2",
            "project_id": "p2",
            "event": "render",
            "level": "error",
            "phase": "compose",
            "message": "Request timed out",
            "error_type": "TimeoutError",
            "details": {},
            "created_at": "2026-05-22T10:00:00Z",
            "resolved_at": "2026-05-23T00:00:00Z",
            "repeat_count": 2,
            "last_seen_at": "2026-05-22T10:00:00Z",
        },
    ]


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------

def test_token_has_prefix_and_hash_is_sha256() -> None:
    token = diagnostics.new_diagnostic_token()
    assert token.startswith("dr_")
    assert len(diagnostics.hash_diagnostic_token(token)) == 64
    # deterministic
    assert diagnostics.hash_diagnostic_token(token) == diagnostics.hash_diagnostic_token(token)


def test_error_signature_is_case_and_whitespace_stable_and_drops_project() -> None:
    a = diagnostics.error_signature("TimeoutError", "render", "compose")
    b = diagnostics.error_signature("timeouterror", "RENDER", " compose ")
    assert a == b
    # different phase → different signature
    assert a != diagnostics.error_signature("TimeoutError", "render", "upload")


def test_build_diagnostic_context_aggregates_metrics() -> None:
    ctx = diagnostics.build_diagnostic_context(_events())
    metrics = ctx["metrics"]
    assert metrics["total_occurrences"] == 7  # 5 + 2 repeat_count
    assert metrics["distinct_events"] == 2
    assert metrics["unique_projects"] == 2
    assert metrics["open_count"] == 1
    assert ctx["failure_cause"] == "TimeoutError"
    assert ctx["affected_files"] == ["core/render.py"]
    assert ctx["affected_phases"][0]["phase"] == "compose"
    assert len(ctx["recent_occurrences"]) == 2
    assert ctx["recommended_next_steps"]  # heuristics fired


def test_build_diagnostic_context_handles_empty() -> None:
    ctx = diagnostics.build_diagnostic_context([])
    assert ctx["metrics"]["total_occurrences"] == 0
    assert ctx["title"]


def test_render_markdown_has_all_sections_and_valid_json_block() -> None:
    ctx = diagnostics.build_diagnostic_context(_events())
    md = diagnostics.render_diagnostic_markdown(
        {"context": ctx, "title": ctx["title"], "created_at": "2026-05-26T00:00:00Z"}
    )
    for header in (
        "## Summary",
        "## Occurrence Metrics",
        "## Top Affected Operations",
        "## Affected Files & Components",
        "## Recent Occurrences",
        "## Recommended Next Steps",
    ):
        assert header in md, f"missing section: {header}"
    # the embedded JSON block must parse
    block = md.split("```json", 1)[1].split("```", 1)[0]
    parsed = json.loads(block)
    assert parsed["metrics"]["total_occurrences"] == 7


# ---------------------------------------------------------------------------
# Admin routing
# ---------------------------------------------------------------------------

def test_admin_diagnostic_link_routes_registered() -> None:
    paths = {getattr(r, "path", "") for r in admin_console_api.router.routes}
    assert "/api/team/{team_id}/error-report/{event_id}/diagnostic-link" in paths
    assert "/api/team/{team_id}/error-report/diagnostic-link/{report_id}/revoke" in paths


# ---------------------------------------------------------------------------
# Public fetch route
# ---------------------------------------------------------------------------

def _client_with_report(monkeypatch, report: dict | None) -> tuple[TestClient, list]:
    """Wire a TestClient whose pgrest helpers return `report`; capture writes."""
    writes: list = []

    async def fake_get(path, params=None):
        return [report] if report is not None else []

    async def fake_write(method, path, *, body=None, params=None, prefer="return=representation"):
        writes.append({"method": method, "body": body, "params": params})
        return []

    monkeypatch.setattr(gateway_diagnostics, "_pgrest_service_get", fake_get)
    monkeypatch.setattr(gateway_diagnostics, "_pgrest_write", fake_write)
    # isolate rate-limit state per test
    gateway_diagnostics._rate_log.clear()

    app = FastAPI()
    gateway_diagnostics.register_diagnostics_routes(app)
    return TestClient(app), writes


def _open_report() -> dict:
    ctx = diagnostics.build_diagnostic_context(_events())
    return {
        "id": "report-1",
        "status": "open",
        "expires_at": (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(),
        "view_count": 0,
        "title": ctx["title"],
        "failure_cause": ctx["failure_cause"],
        "context": ctx,
        "created_at": "2026-05-26T00:00:00Z",
    }


def test_public_fetch_unknown_token_404(monkeypatch) -> None:
    client, writes = _client_with_report(monkeypatch, None)
    resp = client.get("/diagnostics/errors/dr_missing")
    assert resp.status_code == 404
    assert writes == []  # no view bump


def test_public_fetch_markdown_default_and_bumps_view(monkeypatch) -> None:
    client, writes = _client_with_report(monkeypatch, _open_report())
    resp = client.get("/diagnostics/errors/dr_token")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/markdown")
    assert "## Summary" in resp.text
    assert len(writes) == 1
    assert writes[0]["body"]["view_count"] == 1


def test_public_fetch_json_format(monkeypatch) -> None:
    client, _ = _client_with_report(monkeypatch, _open_report())
    resp = client.get("/diagnostics/errors/dr_token?format=json")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    assert resp.json()["metrics"]["total_occurrences"] == 7


def test_public_fetch_revoked_410(monkeypatch) -> None:
    report = _open_report()
    report["status"] = "revoked"
    client, writes = _client_with_report(monkeypatch, report)
    resp = client.get("/diagnostics/errors/dr_token")
    assert resp.status_code == 410
    assert writes == []  # revoked links never count a view


def test_public_fetch_expired_410(monkeypatch) -> None:
    report = _open_report()
    report["expires_at"] = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    client, writes = _client_with_report(monkeypatch, report)
    resp = client.get("/diagnostics/errors/dr_token")
    assert resp.status_code == 410
    assert writes == []


def test_public_fetch_rate_limited_429_without_view_bump(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_DIAGNOSTICS_RPM", "3")
    client, writes = _client_with_report(monkeypatch, _open_report())
    statuses = [client.get("/diagnostics/errors/dr_token").status_code for _ in range(4)]
    assert statuses[:3] == [200, 200, 200]
    assert statuses[3] == 429
    # the 429 must not have bumped a view
    assert len(writes) == 3
