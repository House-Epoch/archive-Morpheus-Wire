"""Actual SDK HTTP scope/metadata-tool boundary, with no network or filesystem.

The in-memory collaborators model account authorization and atomic command
responses. Durable journal SQL, restart, locking, and replay are proved in the
separate project-command PostgreSQL suite, not by these collaborators.
"""
from __future__ import annotations

import asyncio
import base64
from contextlib import asynccontextmanager
from copy import deepcopy
from dataclasses import replace
import hashlib
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from core.project_commands import ProjectCommandError, ProjectCommandService, request_sha256
from core.project_recall import ProjectRecallService, READ_SCOPE
from morpheus_chatgpt.auth import METADATA_WRITES_SETTING, metadata_writes_from_env
from morpheus_chatgpt.oauth_provider import HostedOAuthConfiguration, MorpheusOAuthProvider
from morpheus_chatgpt.oauth_routes import oauth_routes
from morpheus_chatgpt.oauth_store import AuthRecord
from morpheus_chatgpt.server import create_server, http_app

WRITE_SCOPE = "morpheus:write"
OWNER = "00000000-0000-4000-8000-000000000001"
OTHER = "00000000-0000-4000-8000-000000000002"
PROJECT = "project_metadata_fixture"
COMMAND_ID = "67f153d4-490f-4554-b3ad-964ab89a1f0e"
NEXT_COMMAND = "b6086162-3fbc-4a65-8078-ae1b590ac804"
CALLBACK = "https://chatgpt.com/connector_platform_oauth_redirect"
CONFIG = HostedOAuthConfiguration("https://mcp.example/mcp", frozenset({CALLBACK}),
                                  metadata_writes_enabled=True)
SCOPES = READ_SCOPE + " " + WRITE_SCOPE
VERIFIER = "v" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")
STAMP = "2026-10-08T22:00:00+00:00"


class MemoryAuthStore:
    """Test-only CAS store; it does not claim to test durable persistence."""
    def __init__(self):
        self.rows = {}
        self.lock = asyncio.Lock()

    async def get(self, key):
        return deepcopy(self.rows.get(key))

    async def commit(self, expected, writes, *, require_unexpired=frozenset()):
        async with self.lock:
            for key, revision in expected.items():
                row = self.rows.get(key)
                if (row.revision if row else None) != revision:
                    return False
            for key in require_unexpired:
                row = self.rows.get(key)
                if not row or row.payload.get("expires_at", 0) <= int(time.time()):
                    return False
            for key, payload in writes.items():
                row = self.rows.get(key)
                self.rows[key] = AuthRecord(row.revision + 1 if row else 1, deepcopy(payload))
            return True


class Accounts:
    url = "https://accounts.example"
    publishable_key = "sb_publishable_isolated_test_key"

    async def verify_session(self, session):
        return OWNER if session == "isolated-session" else None

    async def is_active(self, subject):
        return subject == OWNER


class Commands:
    def __init__(self):
        self.owner = OWNER
        self.revision = 0
        self.name = "Before"
        self.receipts = {}
        self.calls = []
        self.failure = None

    def owned(self, owner_id, project_id):
        if owner_id != self.owner or project_id != PROJECT:
            raise ProjectCommandError("project_not_found")

    async def rename_owned_project(self, *, owner_id, command):
        self.calls.append(("rename", owner_id, command))
        self.owned(owner_id, command.project_id)
        if self.failure:
            raise self.failure
        digest = request_sha256(owner_id, command)
        receipt = self.receipts.get(command.command_id)
        replayed = receipt is not None
        if receipt:
            if receipt["request_sha256"] != digest:
                raise ProjectCommandError("project_command_identity_conflict")
        else:
            if self.revision != command.expected_metadata_revision:
                raise ProjectCommandError("project_metadata_conflict", current_revision=self.revision)
            self.revision += 1
            self.name = command.name
            receipt = {"schema_version": 1, "command_id": command.command_id,
                "project_id": command.project_id, "command_type": "project.rename",
                "request_sha256": digest, "expected_metadata_revision": command.expected_metadata_revision,
                "applied_metadata_revision": self.revision, "name": command.name, "committed_at": STAMP}
            self.receipts[command.command_id] = receipt
        return {"envelope_schema_version": 1, "replayed": replayed, "receipt": deepcopy(receipt),
            "current": {"project_id": PROJECT, "name": self.name,
                        "metadata_revision": self.revision, "updated_at": STAMP},
            "current_matches_receipt": self.revision == receipt["applied_metadata_revision"]}

    async def get_owned_command(self, *, owner_id, project_id, command_id):
        self.calls.append(("get", owner_id, project_id, command_id))
        self.owned(owner_id, project_id)
        if self.failure:
            raise self.failure
        return deepcopy(self.receipts.get(command_id))


@pytest.fixture
def surface_factory():
    @asynccontextmanager
    async def open_surface(*, enabled=True, store=None, commands=None):
        config = replace(CONFIG, metadata_writes_enabled=enabled)
        accounts, store = Accounts(), store or MemoryAuthStore()
        commands = commands or Commands()
        provider = MorpheusOAuthProvider(config, store, accounts)
        # The connected-account tool and these commands do not call recall's repository.
        server = create_server(config, ProjectRecallService(object()), provider,
            command_service=ProjectCommandService(commands) if enabled else None)
        app = http_app(server, config)
        app.routes.extend(oauth_routes(provider, accounts))
        started, stop = asyncio.Event(), asyncio.Event()
        async def lifespan():
            async with app.router.lifespan_context(app):
                started.set()
                await stop.wait()
        task = asyncio.create_task(lifespan())
        await asyncio.wait_for(started.wait(), 10)
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                    base_url=CONFIG.issuer, follow_redirects=False) as client:
                yield client, provider, commands, store
        finally:
            stop.set()
            await task
    return open_surface


async def register(client, scope=READ_SCOPE):
    body = {"redirect_uris": [CALLBACK],
        "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
        "token_endpoint_auth_method": "client_secret_post", "application_type": "web"}
    if scope is not None:
        body["scope"] = scope
    response = await client.post("/register", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def credentials(info):
    return {"client_id": info["client_id"], "client_secret": info["client_secret"]}


def authorize_params(info, scope=READ_SCOPE):
    params = {"client_id": info["client_id"], "redirect_uri": CALLBACK, "response_type": "code",
        "resource": CONFIG.resource, "state": "caller-state", "code_challenge": CHALLENGE,
        "code_challenge_method": "S256"}
    if scope is not None:
        params["scope"] = scope
    return params


async def pending(client, info, scope=READ_SCOPE):
    response = await client.get("/authorize", params=authorize_params(info, scope))
    assert response.status_code == 302, response.text
    target = response.headers["location"]
    assert target.startswith(CONFIG.issuer + "/oauth/consent?")
    page = await client.get(target)
    assert page.status_code == 200, page.text
    return parse_qs(urlsplit(target).query)["request"][0], page


async def finish(client, info, request_id):
    response = await client.post("/oauth/consent", json={"request": request_id, "approved": True},
        headers={"Origin": CONFIG.issuer, "Authorization": "Bearer isolated-session"})
    assert response.status_code == 200, response.text
    fields = parse_qs(urlsplit(response.json()["redirect_uri"]).query)
    assert fields["state"] == ["caller-state"] and fields["iss"] == [CONFIG.issuer]
    response = await client.post("/token", data={**credentials(info), "grant_type": "authorization_code",
        "code": fields["code"][0], "code_verifier": VERIFIER, "redirect_uri": CALLBACK,
        "resource": CONFIG.resource})
    assert response.status_code == 200, response.text
    return response.json()


async def linked(client, *, registered=READ_SCOPE, requested=READ_SCOPE):
    info = await register(client, registered)
    request_id, page = await pending(client, info, requested)
    return info, await finish(client, info, request_id), page


async def mcp(client, tokens, method="tools/list", params=None):
    response = await client.post("/mcp", headers={"Authorization": "Bearer " + tokens["access_token"],
        "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-11-25"},
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})
    assert response.status_code == 200, response.text
    return response.json()["result"]


async def call(client, tokens, tool_name="morpheus_rename_project", **changes):
    arguments = {"project_id": PROJECT, "command_id": COMMAND_ID}
    if tool_name == "morpheus_rename_project":
        arguments.update(name="After Café 🌙", expected_metadata_revision=0)
    arguments.update(changes)
    return await mcp(client, tokens, "tools/call", {"name": tool_name, "arguments": arguments})


def test_write_configuration_is_explicit_and_defaults_off(monkeypatch):
    monkeypatch.delenv(METADATA_WRITES_SETTING, raising=False)
    assert metadata_writes_from_env() is False
    for value, expected in [("true", True), (" TRUE ", True), ("false", False)]:
        monkeypatch.setenv(METADATA_WRITES_SETTING, value)
        assert metadata_writes_from_env() is expected
    for value in ("", "yes", "1", "enabled"):
        monkeypatch.setenv(METADATA_WRITES_SETTING, value)
        with pytest.raises(RuntimeError):
            metadata_writes_from_env()
    with pytest.raises(ValueError):
        replace(CONFIG, metadata_writes_enabled="true")
    with pytest.raises(ValueError, match="shared project command service"):
        create_server(CONFIG, ProjectRecallService(object()), object())


@pytest.mark.parametrize("enabled", [False, True])
async def test_scopes_and_tools_are_gated_without_breaking_read_links(surface_factory, enabled):
    async with surface_factory(enabled=enabled) as (client, provider, commands, _):
        _, tokens, _ = await linked(client)
        expected_scopes = [READ_SCOPE, WRITE_SCOPE] if enabled else [READ_SCOPE]
        resource = (await client.get("/.well-known/oauth-protected-resource/mcp")).json()
        authority = (await client.get("/.well-known/oauth-authorization-server")).json()
        assert resource["scopes_supported"] == authority["scopes_supported"] == expected_scopes
        assert (await provider.verify_token(tokens["access_token"])).scopes == [READ_SCOPE]
        tools = (await mcp(client, tokens))["tools"]
        assert len(tools) == (8 if enabled else 6)
        names = {tool["name"] for tool in tools}
        assert ("morpheus_rename_project" in names) is enabled
        assert ("morpheus_get_project_command" in names) is enabled
        profile = await mcp(client, tokens, "tools/call", {"name": "morpheus_connected_account"})
        assert profile["structuredContent"] == {"id": OWNER}
        assert commands.calls == []
        if enabled:
            rename = next(t for t in tools if t["name"] == "morpheus_rename_project")
            assert rename["_meta"]["securitySchemes"] == [{"type": "oauth2", "scopes": expected_scopes}]
            assert rename["annotations"]["readOnlyHint"] is False
            assert rename["annotations"]["destructiveHint"] is True
            assert rename["annotations"]["idempotentHint"] is True
            assert set(rename["inputSchema"]["required"]) == {"project_id", "name", "expected_metadata_revision", "command_id"}


async def test_disabled_server_rejects_write_registration(surface_factory):
    async with surface_factory(enabled=False) as (client, _, _, _):
        response = await client.post("/register", json={"redirect_uris": [CALLBACK], "scope": SCOPES})
        assert response.status_code == 400


@pytest.mark.parametrize("enabled", [False, True])
async def test_omitted_registration_scope_is_capability_not_user_permission(surface_factory, enabled):
    async with surface_factory(enabled=enabled) as (client, provider, commands, _):
        info, tokens, page = await linked(client, registered=None, requested=None)
        assert info["scope"] == (SCOPES if enabled else READ_SCOPE)
        assert tokens["scope"] == READ_SCOPE
        assert (await provider.verify_token(tokens["access_token"])).scopes == [READ_SCOPE]
        assert "Connect read access" in page.text
        assert "Connect with project renaming" not in page.text
        assert commands.calls == []
        if enabled:
            denied = await call(client, tokens)
            assert denied["structuredContent"]["error"]["code"] == "insufficient_scope"
            assert commands.calls == []
            request_id, explicit_page = await pending(client, info, SCOPES)
            assert "Connect with project renaming" in explicit_page.text
            explicitly_granted = await finish(client, info, request_id)
            assert explicitly_granted["scope"] == SCOPES
            assert (await provider.verify_token(tokens["access_token"])).scopes == [READ_SCOPE]


@pytest.mark.parametrize("requested", [None, READ_SCOPE])
async def test_client_capability_and_omitted_scope_do_not_grant_write(surface_factory, requested):
    async with surface_factory() as (client, provider, commands, _):
        info, tokens, page = await linked(client, registered=SCOPES, requested=requested)
        assert "Connect read access" in page.text and "Connect with project renaming" not in page.text
        assert tokens["scope"] == READ_SCOPE
        assert (await provider.verify_token(tokens["access_token"])).scopes == [READ_SCOPE]
        denied = await call(client, tokens)
        assert denied["isError"] is True
        assert denied["structuredContent"]["error"]["code"] == "insufficient_scope"
        challenge = denied["_meta"]["mcp/www_authenticate"][0]
        assert 'error="insufficient_scope"' in challenge and 'error_description=' in challenge
        assert 'resource_metadata="https://mcp.example/.well-known/oauth-protected-resource/mcp"' in challenge
        assert 'scope="morpheus:read morpheus:write"' in challenge
        assert commands.calls == []
        upgraded = await client.post("/token", data={**credentials(info), "grant_type": "refresh_token",
            "refresh_token": tokens["refresh_token"], "resource": CONFIG.resource, "scope": SCOPES})
        assert upgraded.status_code == 400 and upgraded.json()["error"] == "invalid_scope"
        assert (await provider.verify_token(tokens["access_token"])).scopes == [READ_SCOPE]


async def test_old_read_registration_cannot_be_silently_upgraded(surface_factory):
    async with surface_factory(enabled=False) as (client, _, _, store):
        info, tokens, _ = await linked(client, registered=None, requested=None)
        assert info["scope"] == READ_SCOPE
    async with surface_factory(store=store) as (client, provider, _, _):
        assert (await provider.get_client(info["client_id"])).scope == READ_SCOPE
        assert (await provider.verify_token(tokens["access_token"])).scopes == [READ_SCOPE]
        response = await client.get("/authorize", params=authorize_params(info, SCOPES))
        assert response.status_code == 303
        assert parse_qs(urlsplit(response.headers["location"]).query)["error"] == ["invalid_scope"]


@pytest.mark.parametrize("scope", ["", WRITE_SCOPE, READ_SCOPE + " " + READ_SCOPE, SCOPES + " unrelated"])
async def test_invalid_requested_scope_sets_cannot_reach_consent(surface_factory, scope):
    async with surface_factory() as (client, _, commands, _):
        info = await register(client, SCOPES)
        response = await client.get("/authorize", params=authorize_params(info, scope))
        assert response.status_code == 303
        assert parse_qs(urlsplit(response.headers["location"]).query)["error"] == ["invalid_scope"]
        assert commands.calls == []


async def test_explicit_write_consent_refresh_and_revocation_keep_stable_subject(surface_factory):
    async with surface_factory() as (client, provider, _, _):
        info, tokens, page = await linked(client, registered=SCOPES, requested=WRITE_SCOPE + " " + READ_SCOPE)
        assert "Connect with project renaming" in page.text
        assert "does not approve or edit Story Atom source" in page.text
        assert tokens["scope"] == SCOPES
        assert (await provider.verify_token(tokens["access_token"])).scopes == [READ_SCOPE, WRITE_SCOPE]
        refreshed = await client.post("/token", data={**credentials(info), "grant_type": "refresh_token",
            "refresh_token": tokens["refresh_token"], "resource": CONFIG.resource})
        assert refreshed.status_code == 200 and refreshed.json()["scope"] == SCOPES
        profile = await mcp(client, refreshed.json(), "tools/call", {"name": "morpheus_connected_account"})
        assert profile["structuredContent"] == {"id": OWNER}
        revoked = await client.post("/revoke", data={**credentials(info), "token": refreshed.json()["access_token"]})
        assert revoked.status_code == 200
        assert await provider.verify_token(tokens["access_token"]) is None
        assert await provider.verify_token(refreshed.json()["access_token"]) is None


async def test_disabling_write_preserves_grants_for_read_and_rejects_pending_write(surface_factory):
    async with surface_factory() as (client, _, _, store):
        info, tokens, _ = await linked(client, registered=SCOPES, requested=SCOPES)
        request_id, _ = await pending(client, info, SCOPES)
        cookie = dict(client.cookies)
    async with surface_factory(enabled=False, store=store) as (client, provider, _, _):
        client.cookies.update(cookie)
        retained = await provider.verify_token(tokens["access_token"])
        assert retained.subject == OWNER and retained.scopes == [READ_SCOPE, WRITE_SCOPE]
        assert len((await mcp(client, tokens))["tools"]) == 6
        page = await client.get("/oauth/consent", params={"request": request_id})
        assert page.status_code == 400
        decision = await client.post("/oauth/consent", json={"request": request_id, "approved": True},
            headers={"Origin": CONFIG.issuer, "Authorization": "Bearer isolated-session"})
        assert decision.status_code == 400
        request_id, page = await pending(client, info, None)
        assert "Connect read access" in page.text
        assert (await finish(client, info, request_id))["scope"] == READ_SCOPE
        assert (await client.post("/revoke", data={**credentials(info), "token": tokens["access_token"]})).status_code == 200
        assert await provider.verify_token(tokens["access_token"]) is None


async def test_shared_command_results_replay_conflict_and_current_owner_enforcement(surface_factory):
    async with surface_factory() as (client, _, commands, _):
        _, tokens, _ = await linked(client, registered=SCOPES, requested=SCOPES)
        first = await call(client, tokens)
        assert first.get("isError", False) is False
        assert first["structuredContent"]["current"]["metadata_revision"] == 1
        assert first["structuredContent"]["replayed"] is False
        replay = await call(client, tokens)
        assert replay["structuredContent"]["replayed"] is True
        assert replay["structuredContent"]["receipt"] == first["structuredContent"]["receipt"]
        assert commands.revision == 1 and len(commands.receipts) == 1
        _, read_tokens, _ = await linked(client)
        inspected = await call(client, read_tokens, tool_name="morpheus_get_project_command")
        assert inspected["structuredContent"]["receipt"] == first["structuredContent"]["receipt"]
        conflict = await call(client, tokens, command_id=NEXT_COMMAND)
        assert conflict["structuredContent"]["error"]["code"] == "project_metadata_conflict"
        assert conflict["structuredContent"]["error"]["current"] == {"metadata_revision": 1}
        identity = await call(client, tokens, name="Different")
        assert identity["structuredContent"]["error"]["code"] == "project_command_identity_conflict"
        commands.owner = OTHER
        for name in ("morpheus_rename_project", "morpheus_get_project_command"):
            denied = await call(client, tokens, tool_name=name)
            assert denied["structuredContent"]["error"]["code"] == "project_not_found"
        assert all(call[1] == OWNER for call in commands.calls)


async def test_receipt_inspection_requires_read_scope_and_never_treats_error_as_absence(surface_factory):
    async with surface_factory() as (client, _, commands, _):
        _, tokens, _ = await linked(client)
        result = await call(client, tokens, tool_name="morpheus_get_project_command")
        assert result["structuredContent"] == {"envelope_schema_version": 1, "receipt": None}
        commands.failure = RuntimeError("private upstream URL and secret must not escape")
        failed = await call(client, tokens, tool_name="morpheus_get_project_command")
        assert failed["isError"] is True
        assert "receipt" not in failed["structuredContent"]
        error = failed["structuredContent"]["error"]
        assert error["outcome_unknown"] is False and error["command_id"] == COMMAND_ID
        assert "secret" not in str(failed) and "upstream" not in str(failed)


@pytest.mark.parametrize("bad_revision", [True, False, "0", 0.0])
async def test_sdk_does_not_coerce_observed_revision(surface_factory, bad_revision):
    async with surface_factory() as (client, _, commands, _):
        _, tokens, _ = await linked(client, registered=SCOPES, requested=SCOPES)
        result = await call(client, tokens, expected_metadata_revision=bad_revision)
        assert result["isError"] is True
        assert commands.calls == []


@pytest.mark.parametrize("failure,code,unknown", [
    (TimeoutError("private"), "project_record_service_unavailable", True),
    (ProjectCommandError("project_metadata_contract_unavailable"), "project_metadata_contract_unavailable", False),
])
async def test_unknown_outcome_and_inactive_contract_keep_same_command_identity(surface_factory, failure, code, unknown):
    async with surface_factory() as (client, _, commands, _):
        _, tokens, _ = await linked(client, registered=SCOPES, requested=SCOPES)
        commands.failure = failure
        result = await call(client, tokens)
        error = result["structuredContent"]["error"]
        assert result["isError"] is True and error["code"] == code
        assert error["command_id"] == COMMAND_ID and error["outcome_unknown"] is unknown
        assert error["action"] == "retry_same_command" and "private" not in str(result)
