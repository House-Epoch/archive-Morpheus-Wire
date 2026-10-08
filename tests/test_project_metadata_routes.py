"""Website/ASGI contract tests with real shared service and HTTPX adapter.

The native identity verifier and record-service responses are controlled test
adapters. Actual PostgreSQL transactions and OAuth linking have separate proofs.
No source folders, providers, production records or external requests are used.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI, HTTPException

from core import idempotency
from core.project_commands import RenameProject, request_sha256
from web.routes.gateway_bridge_projects import register_gateway_bridge_project_routes
from web.routes.project_metadata import observed_metadata_revision

OWNER = "c4f6ab08-3252-4d70-aa7e-49d09c2e82cb"
OTHER = "42121dba-9a89-4e8f-a0c1-9ad293eff4dd"
PROJECT = "project_metadata_web"
COMMAND_ID = "424d6c81-5ec2-4fce-a8b7-ce2c3dfd8185"
SECOND_ID = "424d6c81-5ec2-4fce-a8b7-ce2c3dfd8186"
STAMP = "2026-10-08T22:00:00+00:00"


class Body(httpx.AsyncByteStream):
    def __init__(self, value):
        self.body = json.dumps(value, ensure_ascii=False).encode("utf-8")

    async def __aiter__(self):
        yield self.body


def response(value, status=200):
    return httpx.Response(status, headers={"Content-Type": "application/json"}, stream=Body(value))


class Records:
    def __init__(self):
        self.name = "Original name"
        self.revision = 0
        self.receipts = {}
        self.requests = []
        self.accepted = 0
        self.lose_next_acknowledgement = False

    async def __call__(self, request):
        self.requests.append(request)
        assert request.url.host == "records.example.test"
        assert request.headers["apikey"] == "sb_secret_fixture_only"
        assert "authorization" not in request.headers and "cookie" not in request.headers
        if request.method == "POST":
            assert request.url.path == "/rest/v1/rpc/morpheuswire_rename_project"
            value = json.loads(request.content)
            if value["p_owner_user_id"] != OWNER or value["p_project_id"] != PROJECT:
                return response({"code": "PT404", "message": "project_not_found"}, 404)
            command = RenameProject(PROJECT, value["p_command_id"], value["p_expected_metadata_revision"], value["p_name"])
            digest = request_sha256(OWNER, command)
            receipt = self.receipts.get(command.command_id)
            replayed = receipt is not None
            if replayed and receipt["request_sha256"] != digest:
                return response({"code": "PT409", "message": "project_command_identity_conflict"}, 409)
            if not replayed:
                if command.expected_metadata_revision != self.revision:
                    return response({"code": "PT409", "message": "project_metadata_conflict",
                                     "details": json.dumps({"metadata_revision": self.revision})}, 409)
                receipt = {"schema_version": 1, "command_id": command.command_id,
                           "project_id": PROJECT, "command_type": "project.rename",
                           "request_sha256": digest, "expected_metadata_revision": self.revision,
                           "applied_metadata_revision": self.revision + 1, "name": command.name,
                           "committed_at": STAMP}
                self.receipts[command.command_id] = receipt
                self.name, self.revision = command.name, self.revision + 1
                self.accepted += 1
            if self.lose_next_acknowledgement:
                self.lose_next_acknowledgement = False
                raise httpx.ReadError("Lost response after recorded acceptance", request=request)
            return response({"envelope_schema_version": 1, "replayed": replayed, "receipt": receipt,
                             "current": {"project_id": PROJECT, "name": self.name,
                                         "metadata_revision": self.revision, "updated_at": STAMP},
                             "current_matches_receipt": self.revision == receipt["applied_metadata_revision"]})
        if request.url.path == "/rest/v1/user_projects":
            allowed = request.url.params["owner_user_id"] == "eq." + OWNER and request.url.params["id"] == "eq." + PROJECT
            return response([{"id": PROJECT, "owner_user_id": OWNER}] if allowed else [])
        assert request.method == "GET" and request.url.path == "/rest/v1/morpheuswire_project_metadata_commands"
        assert request.url.params["owner_user_id"] == "eq." + OWNER
        receipt = self.receipts.get(request.url.params["command_id"].removeprefix("eq."))
        return response([{**receipt, "owner_user_id": OWNER}] if receipt else [])


@asynccontextmanager
async def harness(*, auth_enabled=True, persistence_error=False):
    records = Records()
    identities = []

    async def authenticate(request):
        identities.append(request.headers.get("authorization"))
        if request.headers.get("authorization") == "Bearer owner-fixture":
            return {"id": OWNER}
        if request.headers.get("authorization") == "Bearer other-fixture":
            return {"id": OTHER}
        raise HTTPException(status_code=401, detail="Authentication required")

    def forbidden(*_args, **_kwargs):
        raise AssertionError("Metadata commands must not read a replica or start local execution")

    async with httpx.AsyncClient(transport=httpx.MockTransport(records),
                                cookies={"end_user_session": "never_forward"},
                                headers={"Authorization": "Bearer never_forward"}) as record_client:
        persistence = SimpleNamespace(
            settings=SimpleNamespace(url="https://records.example.test", service_role_key="sb_secret_fixture_only"),
            client=record_client,
            _headers=lambda extra: {"apikey": "sb_secret_fixture_only", **extra},
        )

        def get_persistence(_client):
            if persistence_error:
                raise RuntimeError("/private/owner/project token=super-secret")
            return persistence

        deps = SimpleNamespace(auth_enabled=lambda: auth_enabled, require_authenticated_user=authenticate,
                               http_client=record_client, get_projects_persistence=get_persistence,
                               resolve_authorized_project_dir=forbidden, user_project_dir=forbidden,
                               ensure_runtime_backend=forbidden)
        app = FastAPI()
        register_gateway_bridge_project_routes(app, lambda: deps)
        app.add_middleware(idempotency.IdempotencyASGIMiddleware)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://website.example.test",
                                    headers={"Authorization": "Bearer owner-fixture"}) as client:
            yield client, records, identities


def intent(*, command=COMMAND_ID, revision=0, name="Reviewed title 🌙"):
    return {"command_id": command, "expected_metadata_revision": revision, "name": name}


def test_metadata_native_route_uses_shared_revision_command_without_a_replica():
    async def check():
        async with harness() as (client, records, _):
            result = await client.patch("/bridge/projects/" + PROJECT, json=intent())
            assert result.status_code == 200, result.text
            assert result.json()["current"] == {"project_id": PROJECT, "name": "Reviewed title 🌙",
                                               "metadata_revision": 1, "updated_at": STAMP}
            assert result.json()["receipt"]["command_id"] == COMMAND_ID
            assert records.accepted == 1 and len(records.requests) == 1
    asyncio.run(check())


def test_lost_acknowledgement_is_recoverable_by_receipt_and_same_command():
    async def check():
        async with harness() as (client, records, _):
            records.lose_next_acknowledgement = True
            first = await client.patch("/bridge/projects/" + PROJECT, json=intent())
            assert first.status_code == 503
            assert first.json()["detail"]["outcome_unknown"] is True
            assert first.json()["detail"]["command_id"] == COMMAND_ID
            saved = await client.get(f"/bridge/projects/{PROJECT}/commands/{COMMAND_ID}")
            assert saved.status_code == 200 and saved.json()["receipt"]["name"] == records.name
            replay = await client.patch("/bridge/projects/" + PROJECT, json=intent())
            assert replay.status_code == 200 and replay.json()["replayed"] is True
            assert replay.json()["receipt"] == saved.json()["receipt"]
            assert records.accepted == 1
    asyncio.run(check())


def test_stale_revision_and_rebound_command_are_rejected_without_rebase():
    async def check():
        async with harness() as (client, records, _):
            assert (await client.patch("/bridge/projects/" + PROJECT, json=intent())).status_code == 200
            for body, code in [(intent(command=SECOND_ID, name="Stale"), "project_metadata_conflict"),
                               (intent(name="Rebound"), "project_command_identity_conflict")]:
                result = await client.patch("/bridge/projects/" + PROJECT, json=body)
                assert result.status_code == 409 and result.json()["detail"]["code"] == code
            assert records.accepted == 1 and records.revision == 1
    asyncio.run(check())


def test_receipt_lookup_distinguishes_confirmed_absence_from_missing_ownership():
    async def check():
        async with harness() as (client, records, _):
            empty = await client.get(f"/bridge/projects/{PROJECT}/commands/{COMMAND_ID}")
            assert empty.status_code == 200 and empty.json() == {"envelope_schema_version": 1, "receipt": None}
            foreign = await client.get(f"/bridge/projects/{PROJECT}/commands/{COMMAND_ID}",
                                       headers={"Authorization": "Bearer other-fixture"})
            assert foreign.status_code == 404 and foreign.json()["detail"]["code"] == "project_not_found"
            assert len(records.requests) == 4  # three owned checks and one rejected owner lookup
    asyncio.run(check())


def test_command_bypasses_legacy_unscoped_response_cache_and_reauthenticates(monkeypatch):
    async def unexpected(*_args, **_kwargs):
        raise AssertionError("Shared commands must not read or populate the legacy response cache")
    monkeypatch.setattr(idempotency, "_storage_configured", lambda: True)
    for method in ("_fetch_cached", "_insert_pending", "_update_response"):
        monkeypatch.setattr(idempotency, method, unexpected)

    async def check():
        async with harness() as (client, records, identities):
            key = {"Idempotency-Key": COMMAND_ID}
            assert (await client.patch("/bridge/projects/" + PROJECT, json=intent(), headers=key)).status_code == 200
            other = await client.patch("/bridge/projects/" + PROJECT, json=intent(),
                                        headers={**key, "Authorization": "Bearer other-fixture"})
            assert other.status_code == 404
            assert identities == ["Bearer owner-fixture", "Bearer other-fixture"]
            assert records.accepted == 1
    asyncio.run(check())


@pytest.mark.parametrize("enabled,authorization", [(False, "Bearer owner-fixture"), (True, "Bearer unknown")])
def test_missing_verified_native_auth_cannot_use_server_persistence(enabled, authorization):
    async def check():
        async with harness(auth_enabled=enabled) as (client, records, _):
            result = await client.patch("/bridge/projects/" + PROJECT, json=intent(), headers={"Authorization": authorization})
            assert result.status_code == 401 and records.requests == []
    asyncio.run(check())


@pytest.mark.parametrize("body,status", [
    ({"name": "Legacy browser"}, 428),
    ({"command_id": COMMAND_ID, "name": "Missing revision"}, 428),
    ({**intent(), "owner_user_id": OTHER}, 400),
    ({**intent(), "status": "approved"}, 400),
    ({**intent(), "expected_metadata_revision": True}, 400),
    ({**intent(), "expected_metadata_revision": "0"}, 400),
    ({**intent(), "command_id": "not-a-command"}, 400),
])
def test_invalid_or_legacy_requests_do_not_read_or_write_records(body, status):
    async def check():
        async with harness() as (client, records, _):
            result = await client.patch("/bridge/projects/" + PROJECT, json=body)
            assert result.status_code == status and records.requests == []
    asyncio.run(check())


@pytest.mark.parametrize("body,status", [
    (b'{"name":"A","name":"B"}', 400), (b'{"name":NaN}', 400),
    (b'{"expected_metadata_revision":0.0}', 400), (b'[]', 400),
    (b'"' + b'a' * 9000 + b'"', 413), (b'\xff', 400),
])
def test_ambiguous_or_oversized_command_bodies_stop_before_persistence(body, status):
    async def check():
        async with harness() as (client, records, _):
            result = await client.patch("/bridge/projects/" + PROJECT, content=body,
                                        headers={"Content-Type": "application/json"})
            assert result.status_code == status and records.requests == []
    asyncio.run(check())


def test_server_configuration_failure_is_bounded_and_retains_valid_command_identity():
    async def check():
        async with harness(persistence_error=True) as (client, records, _):
            result = await client.patch("/bridge/projects/" + PROJECT, json=intent())
            assert result.status_code == 503 and records.requests == []
            assert result.json()["detail"]["command_id"] == COMMAND_ID
            assert result.json()["detail"]["outcome_unknown"] is False
            assert "super-secret" not in result.text and "/private/owner" not in result.text
    asyncio.run(check())


@pytest.mark.parametrize("value,expected", [(0, 0), (7, 7), (None, None), (True, None), ("0", None),
                                            (-1, None), (9_007_199_254_740_992, None)])
def test_metadata_revision_read_never_fabricates_or_rounds(value, expected):
    assert observed_metadata_revision(value) == expected
