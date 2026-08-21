"""A duplicate must not be told "pending" about a request that already answered.

The cache write is fire-and-forget *after* the response has streamed to the
client, so a client re-sending the same key the instant it reads the response
arrived while the row was still ``pending``. It got 409
``idempotent_request_pending`` for an operation that had already produced a
result.

That mattered because the Studio's rebind retry re-sent the same
Idempotency-Key on any 409, so the conflict overwrote the two 409 recovery
contracts the UI depends on -- ``job_dead_lettered`` and
``authoring_revision_mismatch`` -- and the retry button stopped being able to
free a stalled project (live 2026-08-21).
"""
from __future__ import annotations

import asyncio
import base64
import json
from datetime import datetime, timezone
from typing import Any

import pytest

import core.idempotency as idem


def _scope(key: str = "key-1") -> dict[str, Any]:
    return {
        "type": "http",
        "method": "POST",
        "path": "/runtime/project-a/workers/atom_outline/retry",
        "headers": [(b"idempotency-key", key.encode())],
    }


def _pending_row() -> dict[str, Any]:
    return {
        "state": "pending",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def _complete_row(status: int = 200, body: bytes = b'{"ok":true}') -> dict[str, Any]:
    return {
        "state": "complete",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "response_status": status,
        "response_headers": {"content-type": "application/json"},
        "response_body": base64.b64encode(body).decode("ascii"),
    }


async def _drive(app_status: int = 200, app_body: bytes = b'{"fresh":true}') -> dict[str, Any]:
    """Run the middleware over a stub app and report what the client saw."""
    handler_ran = {"count": 0}

    async def app(scope, receive, send):
        handler_ran["count"] += 1
        await send({
            "type": "http.response.start",
            "status": app_status,
            "headers": [(b"content-type", b"application/json")],
        })
        await send({"type": "http.response.body", "body": app_body, "more_body": False})

    sent: list[dict[str, Any]] = []

    async def send(message):
        sent.append(message)

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    await idem.IdempotencyASGIMiddleware(app)(_scope(), receive, send)

    start = next(m for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body") or b"" for m in sent if m["type"] == "http.response.body")
    return {"status": start["status"], "body": body, "handler_calls": handler_ran["count"]}


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Nothing here should reach Supabase; each test supplies its own reads."""
    async def _noop(*_args, **_kwargs):
        return None

    monkeypatch.setattr(idem, "_update_response", _noop)
    monkeypatch.setattr(idem, "_delete_key", _noop)
    monkeypatch.setattr(idem, "_insert_pending", lambda *_a, **_k: _true())


async def _true() -> bool:
    return True


def _fetch_sequence(monkeypatch, rows: list[dict[str, Any] | None]) -> list[int]:
    """Serve `rows` to successive `_fetch_cached` calls, then repeat the last."""
    calls = [0]

    async def fake_fetch(_cache_key: str):
        index = min(calls[0], len(rows) - 1)
        calls[0] += 1
        return rows[index]

    monkeypatch.setattr(idem, "_fetch_cached", fake_fetch)
    return calls


def test_a_duplicate_replays_a_result_that_lands_while_it_waits(monkeypatch) -> None:
    # The race: the twin's fire-and-forget cache write completes a moment after
    # the client re-sent the key.
    _fetch_sequence(monkeypatch, [_pending_row(), _complete_row(body=b'{"replayed":true}')])

    result = asyncio.run(_drive())

    assert result["status"] == 200
    assert json.loads(result["body"]) == {"replayed": True}
    # And the operation was not run a second time.
    assert result["handler_calls"] == 0


def test_a_twin_that_never_finishes_still_conflicts(monkeypatch) -> None:
    # The window is a grace period, not a promise. A duplicate of a genuinely
    # long-running operation must still be refused rather than double-executed.
    _fetch_sequence(monkeypatch, [_pending_row()])

    result = asyncio.run(_drive())

    assert result["status"] == 409
    assert json.loads(result["body"]) == {"error": "idempotent_request_pending"}
    assert result["handler_calls"] == 0


def test_a_released_key_proceeds_instead_of_conflicting(monkeypatch) -> None:
    # A 5xx is deliberately not cached: the twin deletes the row. The key is
    # free, so the duplicate is a fresh attempt and must be allowed to run --
    # refusing it would strand the caller behind a failure that was not cached
    # precisely so it could be retried.
    _fetch_sequence(monkeypatch, [_pending_row(), None])

    result = asyncio.run(_drive(app_status=200, app_body=b'{"fresh":true}'))

    assert result["status"] == 200
    assert json.loads(result["body"]) == {"fresh": True}
    assert result["handler_calls"] == 1


def test_a_completed_key_replays_without_waiting(monkeypatch) -> None:
    # The pre-existing fast path, guarded so the new wait cannot be reached on
    # a key that was already settled.
    calls = _fetch_sequence(monkeypatch, [_complete_row(body=b'{"cached":true}')])

    result = asyncio.run(_drive())

    assert result["status"] == 200
    assert json.loads(result["body"]) == {"cached": True}
    assert calls[0] == 1, "a settled key must not enter the pending wait"
