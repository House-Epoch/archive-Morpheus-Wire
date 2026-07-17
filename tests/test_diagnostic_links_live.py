"""Live, end-to-end round-trip for Error Diagnostic Report Links (EDRL).

Unlike ``test_diagnostic_links.py`` (which mocks PostgREST), this exercises the
real Supabase ``morpheuswire_error_diagnostic_reports`` table through the exact
service-role path the admin endpoint uses, then drives the public fetch route
against those real rows and asserts the full status/format/view-count contract.

It is **opt-in** so it never runs in the normal suite or in CI without live
credentials. Enable it with::

    RUN_LIVE_EDRL_TESTS=1 \
    SUPABASE_URL=... SUPABASE_SERVICE_ROLE_KEY=... SUPABASE_ANON_KEY=... \
    pytest tests/test_diagnostic_links_live.py -v

Requires the migration ``supabase/migrations/20260526120000_morpheuswire_error_diagnostic_reports.sql``
to be applied to the target database first; if the table is absent the test
fails loudly pointing at the migration (rather than silently passing).

The test inserts rows under a synthetic, namespaced ``team_id`` and always
deletes everything it created in a ``finally`` block, so it leaves no residue.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from web.admin_console import diagnostics
from web.admin_console.postgrest import _pgrest_service_get, _pgrest_write
from web.routes import gateway_diagnostics

_RUN_LIVE = os.getenv("RUN_LIVE_EDRL_TESTS") == "1"
_HAVE_CREDS = bool(os.getenv("SUPABASE_URL") and os.getenv("SUPABASE_SERVICE_ROLE_KEY"))

pytestmark = [
    pytest.mark.live,
    pytest.mark.network,
    pytest.mark.skipif(
        not (_RUN_LIVE and _HAVE_CREDS),
        reason="live EDRL test: set RUN_LIVE_EDRL_TESTS=1 + SUPABASE_URL + SUPABASE_SERVICE_ROLE_KEY",
    ),
]

_TABLE = "morpheuswire_error_diagnostic_reports"
# Namespaced so cleanup (and any human inspection) can target only our rows.
_TEAM_ID = f"edrl-live-test-{uuid.uuid4()}"


def _run(coro):
    """Drive an async PostgREST helper from the synchronous test body.

    Safe because TestClient runs the app in its own portal thread, so the main
    thread has no running event loop between route calls.
    """
    return asyncio.run(coro)


def _events() -> list[dict]:
    # Mirrors the unit-test fixture so the rendered report is predictable
    # (TimeoutError → fires the timeout heuristic; total_occurrences == 7).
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


async def _insert_report(*, token: str, expires_at: str, status: str = "open") -> dict:
    """Insert a report the same way the admin generate endpoint does."""
    context = diagnostics.build_diagnostic_context(_events())
    metrics = context.get("metrics", {})
    payload = {
        "team_id": _TEAM_ID,
        "error_signature": diagnostics.error_signature("TimeoutError", "render", "compose"),
        "source_event_id": str(uuid.uuid4()),
        "token_hash": diagnostics.hash_diagnostic_token(token),
        "status": status,
        "title": context.get("title"),
        "failure_cause": context.get("failure_cause"),
        "occurrence_count": metrics.get("total_occurrences", 0),
        "first_seen": metrics.get("first_seen"),
        "last_seen": metrics.get("last_seen"),
        "project_ids": context.get("affected_projects", []),
        "affected_phases": [p["phase"] for p in context.get("affected_phases", []) if isinstance(p, dict)],
        "context": context,
        "created_by": "edrl-live-test",
        "expires_at": expires_at,
    }
    rows = await _pgrest_write("POST", _TABLE, body=payload)
    assert rows, "insert returned no row (check prefer=return=representation)"
    return rows[0]


async def _read_view_count(report_id: str) -> int:
    rows = await _pgrest_service_get(
        _TABLE, params={"id": f"eq.{report_id}", "select": "view_count", "limit": "1"}
    )
    assert rows, f"report {report_id} not found on read-back"
    return int(rows[0].get("view_count") or 0)


async def _revoke(report_id: str) -> None:
    await _pgrest_write(
        "PATCH",
        _TABLE,
        body={"status": "revoked"},
        params={"id": f"eq.{report_id}"},
        prefer="return=minimal",
    )


async def _delete(report_id: str) -> None:
    await _pgrest_write(
        "DELETE", _TABLE, params={"id": f"eq.{report_id}"}, prefer="return=minimal"
    )


def _require_table() -> None:
    """Fail loudly (not skip) if the migration hasn't been applied."""
    try:
        _run(_pgrest_service_get(_TABLE, params={"limit": "1"}))
    except HTTPException as exc:  # PostgREST 404 PGRST205 → table missing
        pytest.fail(
            f"Table public.{_TABLE} is not reachable (status={exc.status_code}). "
            "Apply supabase/migrations/20260526120000_morpheuswire_error_diagnostic_reports.sql "
            "to this database, then re-run."
        )


def _client() -> TestClient:
    app = FastAPI()
    gateway_diagnostics.register_diagnostics_routes(app)
    return TestClient(app)


def test_live_diagnostic_link_round_trip(monkeypatch) -> None:
    _require_table()

    future = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()

    open_token = diagnostics.new_diagnostic_token()
    expired_token = diagnostics.new_diagnostic_token()
    rate_token = diagnostics.new_diagnostic_token()

    created_ids: list[str] = []
    try:
        open_row = _run(_insert_report(token=open_token, expires_at=future))
        expired_row = _run(_insert_report(token=expired_token, expires_at=past))
        rate_row = _run(_insert_report(token=rate_token, expires_at=future))
        created_ids = [open_row["id"], expired_row["id"], rate_row["id"]]

        client = _client()

        # --- Markdown default (200) + JSON (200), two successful views ---------
        monkeypatch.setenv("MORPHEUSWIRE_DIAGNOSTICS_RPM", "1000")
        gateway_diagnostics._rate_log.clear()

        md = client.get(f"/diagnostics/errors/{open_token}")
        assert md.status_code == 200, md.text
        assert md.headers["content-type"].startswith("text/markdown")
        assert "## Summary" in md.text
        assert "TimeoutError" in md.text

        js = client.get(f"/diagnostics/errors/{open_token}?format=json")
        assert js.status_code == 200, js.text
        assert js.headers["content-type"].startswith("application/json")
        assert js.json()["metrics"]["total_occurrences"] == 7

        assert _run(_read_view_count(open_row["id"])) == 2, "two fetches must bump view_count to 2"

        # --- Unknown token (404), no row touched ------------------------------
        missing = client.get(f"/diagnostics/errors/{diagnostics.new_diagnostic_token()}")
        assert missing.status_code == 404

        # --- Revoked (410), view_count frozen ---------------------------------
        _run(_revoke(open_row["id"]))
        before_revoke = _run(_read_view_count(open_row["id"]))
        gone = client.get(f"/diagnostics/errors/{open_token}")
        assert gone.status_code == 410
        assert _run(_read_view_count(open_row["id"])) == before_revoke, "revoked fetch must not bump view"

        # --- Expired (410), view stays 0 --------------------------------------
        expired = client.get(f"/diagnostics/errors/{expired_token}")
        assert expired.status_code == 410
        assert _run(_read_view_count(expired_row["id"])) == 0, "expired fetch must not bump view"

        # --- Rate limited (429), only allowed fetches bump view ---------------
        monkeypatch.setenv("MORPHEUSWIRE_DIAGNOSTICS_RPM", "3")
        gateway_diagnostics._rate_log.clear()
        statuses = [client.get(f"/diagnostics/errors/{rate_token}").status_code for _ in range(4)]
        assert statuses == [200, 200, 200, 429], statuses
        assert _run(_read_view_count(rate_row["id"])) == 3, "429 must not bump view beyond the 3 allowed"
    finally:
        for report_id in created_ids:
            try:
                _run(_delete(report_id))
            except Exception as exc:  # noqa: BLE001 - cleanup must not mask the real failure
                print(f"WARNING: failed to delete live test report {report_id}: {exc}")
