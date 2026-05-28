from __future__ import annotations

from types import SimpleNamespace

from web import gateway_app, gateway_write_leases


def setup_function() -> None:
    gateway_write_leases._write_leases.clear()


def test_gateway_app_reexports_write_lease_helpers() -> None:
    assert gateway_app.session_id_from_request is gateway_write_leases.session_id_from_request
    assert gateway_app._implicit_session_id is gateway_write_leases.implicit_session_id
    assert gateway_app._upsert_write_lease is gateway_write_leases.upsert_write_lease
    assert gateway_app._write_lease_payload is gateway_write_leases.write_lease_payload
    assert gateway_app._write_lease_headers is gateway_write_leases.write_lease_headers
    assert gateway_app._writer_lease_conflict_response is gateway_write_leases.writer_lease_conflict_response


def test_session_id_from_request_sanitizes_and_bounds_header() -> None:
    request = SimpleNamespace(headers={"x-morpheuswire-session-id": "abc$%^:def" * 40})

    session_id = gateway_write_leases.session_id_from_request(request)

    assert "$" not in session_id
    assert "%" not in session_id
    assert session_id.startswith("abc:def")
    assert len(session_id) == 160


def test_write_lease_payload_identifies_current_holder(monkeypatch) -> None:
    monkeypatch.setattr(gateway_write_leases.random, "uniform", lambda _start, _end: 0.0)

    lease = gateway_write_leases.upsert_write_lease(
        "project-a",
        "user-a",
        "user@example.com",
        "session-a",
        claim_if_missing=True,
    )

    assert lease is not None
    assert gateway_write_leases.write_lease_payload("project-a", "user-a", "session-a")["mine"] is True
    assert gateway_write_leases.write_lease_payload("project-a", "user-b", "session-b")["mine"] is False
    assert gateway_write_leases.write_lease_headers("project-a", "user-a", "session-a")["X-Writer-Lease-Mine"] == "1"


def test_runtime_request_classifiers() -> None:
    assert gateway_write_leases.runtime_workspace_request("p1", "/api/projects/p1/workspace", "GET") is True
    assert gateway_write_leases.runtime_workspace_request("p1", "/api/projects/p1/workspace", "POST") is False
    assert gateway_write_leases.runtime_mutation_request("PATCH") is True
    assert gateway_write_leases.runtime_mutation_request("OPTIONS") is False

