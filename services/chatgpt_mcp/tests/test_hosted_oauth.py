"""No network or provider execution: SDK HTTP OAuth + durable-store acceptance."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest

from core.project_recall import ProjectRecallService, READ_SCOPE
from morpheus_chatgpt.auth import AuthenticationUnavailable
from morpheus_chatgpt.oauth_provider import (
    HostedOAuthConfiguration, MorpheusOAuthProvider, SupabaseAccountAuthority,
)
from morpheus_chatgpt.oauth_routes import oauth_routes
from morpheus_chatgpt.oauth_store import RpcAuthStore, SQLiteAuthStore, record_key
from morpheus_chatgpt.server import create_server, http_app
from test_project_recall import OWNER, OTHER, Repository, MEDIA_SHA

CONFIG = HostedOAuthConfiguration("https://mcp.example/mcp",
    frozenset({"https://chatgpt.com/connector_platform_oauth_redirect"}))
CALLBACK = next(iter(CONFIG.redirect_uris))
SESSION = "isolated-existing-account-session"
VERIFIER = "v" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")
ROOT = Path(__file__).resolve().parents[3]


class Accounts:
    url = "https://accounts.example"
    publishable_key = "sb_publishable_isolated_test_key"
    active = True
    unavailable = False

    async def verify_session(self, session):
        return OWNER if session == SESSION and self.active else None

    async def is_active(self, subject):
        if self.unavailable:
            raise AuthenticationUnavailable("authentication_backend_unavailable")
        return self.active and subject == OWNER


@pytest.fixture
async def hosted(tmp_path):
    store = SQLiteAuthStore(tmp_path / "oauth.db")
    accounts = Accounts()
    provider = MorpheusOAuthProvider(CONFIG, store, accounts)
    app = http_app(create_server(CONFIG, ProjectRecallService(Repository()), provider), CONFIG)
    app.routes.extend(oauth_routes(provider, accounts))
    started, stop = asyncio.Event(), asyncio.Event()
    async def lifespan():
        async with app.router.lifespan_context(app):
            started.set()
            await stop.wait()
    task = asyncio.create_task(lifespan())
    await asyncio.wait_for(started.wait(), timeout=10)
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=CONFIG.issuer,
                                     follow_redirects=False) as client:
            yield client, provider, accounts, store
    finally:
        stop.set()
        await task


async def register(client, method="client_secret_post", **changes):
    body = {"redirect_uris": [CALLBACK], "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"], "token_endpoint_auth_method": method,
            "scope": READ_SCOPE, "application_type": "web"}
    body.update(changes)
    response = await client.post("/register", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def credentials(info):
    result = {"client_id": info["client_id"]}
    if info.get("client_secret"):
        result["client_secret"] = info["client_secret"]
    return result


async def pending(client, info, **changes):
    params = {"client_id": info["client_id"], "redirect_uri": CALLBACK, "response_type": "code",
              "resource": CONFIG.resource, "scope": READ_SCOPE, "state": "caller-owned-state",
              "code_challenge": CHALLENGE, "code_challenge_method": "S256"}
    params.update(changes)
    response = await client.get("/authorize", params=params)
    assert response.status_code == 302, response.text
    url = response.headers["location"]
    assert url.startswith(CONFIG.issuer + "/oauth/consent?")
    page = await client.get(url)
    assert page.status_code == 200, page.text
    return parse_qs(urlsplit(url).query)["request"][0], page


async def approve(client, request_id):
    response = await client.post("/oauth/consent", headers={"Origin": CONFIG.issuer,
        "Authorization": "Bearer " + SESSION}, json={"request": request_id, "approved": True})
    assert response.status_code == 200, response.text
    target = response.json()["redirect_uri"]
    fields = parse_qs(urlsplit(target).query)
    assert fields["iss"] == [CONFIG.issuer]
    assert fields["state"] == ["caller-owned-state"]
    return fields["code"][0]


async def exchange(client, info, code, **changes):
    body = {**credentials(info), "grant_type": "authorization_code", "code": code,
            "code_verifier": VERIFIER, "redirect_uri": CALLBACK, "resource": CONFIG.resource}
    body.update(changes)
    return await client.post("/token", data=body)


async def linked(client, method="client_secret_post"):
    info = await register(client, method)
    request_id, page = await pending(client, info)
    code = await approve(client, request_id)
    response = await exchange(client, info, code)
    assert response.status_code == 200, response.text
    return info, response.json(), code, page


async def mcp(client, token, method, params=None):
    return await client.post("/mcp", headers={"Authorization": "Bearer " + token,
        "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-11-25"},
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


@pytest.mark.parametrize("method", ["client_secret_post", "none"])
async def test_full_sdk_flow_profile_recall_media_and_revocation(hosted, method):
    client, provider, _, store = hosted
    metadata = (await client.get("/.well-known/oauth-authorization-server")).json()
    assert metadata["issuer"] == CONFIG.issuer
    assert metadata["authorization_response_iss_parameter_supported"] is True
    assert metadata["token_endpoint_auth_methods_supported"] == ["client_secret_post", "none"]
    info, tokens, code, page = await linked(client, method)
    assert "HttpOnly" in page.headers["set-cookie"] and "Secure" in page.headers["set-cookie"]
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert page.headers["referrer-policy"] == "no-referrer"
    assert "localStorage" not in page.text and "sessionStorage" not in page.text

    profile = await mcp(client, tokens["access_token"], "tools/call", {"name": "morpheus_connected_account"})
    assert profile.json()["result"]["structuredContent"] == {"id": OWNER}
    tools = (await mcp(client, tokens["access_token"], "tools/list")).json()["result"]["tools"]
    profile_tool = next(t for t in tools if t["name"] == "morpheus_connected_account")
    assert profile_tool["_meta"]["openai/profile"] is True
    assert profile_tool["outputSchema"]["additionalProperties"] is False
    assert profile_tool["outputSchema"]["required"] == ["id"]
    media = await mcp(client, tokens["access_token"], "tools/call",
                     {"name": "morpheus_deliver_media", "arguments": {
                         "project_id": "project-one", "asset_id": "media-one", "expected_sha256": MEDIA_SHA}})
    assert media.json()["result"]["structuredContent"]["expires_in_seconds"] == 300
    denied = await mcp(client, tokens["access_token"], "tools/call",
                      {"name": "morpheus_get_project", "arguments": {"project_id": "foreign-project"}})
    assert denied.json()["result"]["isError"] is True
    with sqlite3.connect(store.path) as db:
        persisted = "\n".join(row[0] for row in db.execute("select payload from oauth_records"))
    for secret in [code, tokens["access_token"], tokens["refresh_token"], info.get("client_secret"), SESSION]:
        if secret:
            assert secret not in persisted

    revoked = await client.post("/revoke", data={**credentials(info), "token": tokens["access_token"]})
    assert revoked.status_code == 200
    assert await provider.verify_token(tokens["access_token"]) is None


async def test_restart_reads_same_grant_and_no_raw_secrets(hosted):
    client, _, _, store = hosted
    _, tokens, _, _ = await linked(client)
    script = """
import asyncio,json,sys
from pathlib import Path
from morpheus_chatgpt.oauth_provider import HostedOAuthConfiguration,MorpheusOAuthProvider
from morpheus_chatgpt.oauth_store import SQLiteAuthStore
class Accounts:
    async def is_active(self,subject): return True
config=HostedOAuthConfiguration('https://mcp.example/mcp',frozenset({'https://chatgpt.com/connector_platform_oauth_redirect'}))
provider=MorpheusOAuthProvider(config,SQLiteAuthStore(Path(sys.argv[1])),Accounts())
token=asyncio.run(provider.verify_token(json.loads(sys.stdin.read())['token']))
print(json.dumps({'subject':token.subject,'resource':token.resource}))
"""
    result = subprocess.run([sys.executable, "-c", script, str(store.path)], input=json.dumps({"token": tokens["access_token"]}),
                            text=True, capture_output=True, cwd=ROOT, timeout=30, check=True)
    assert json.loads(result.stdout) == {"subject": OWNER, "resource": CONFIG.resource}
    # Connections from all adapter calls are closed, including on Windows.
    moved = store.path.with_name("reopened.db")
    store.path.rename(moved)
    assert moved.exists()


async def test_wrong_resource_duplicates_callback_and_pkce_are_rejected(hosted):
    client, provider, _, _ = hosted
    info = await register(client)
    request_id, _ = await pending(client, info)
    code = await approve(client, request_id)
    for resource in ["", "https://other.example/mcp", CONFIG.resource + "/"]:
        assert (await exchange(client, info, code, resource=resource)).status_code == 400
    assert (await exchange(client, info, code, code_verifier="x" * 64)).status_code == 400
    body = {**credentials(info), "grant_type": "authorization_code", "code": code, "code_verifier": VERIFIER,
            "redirect_uri": CALLBACK, "resource": CONFIG.resource}
    from urllib.parse import urlencode
    duplicate = urlencode(body) + "&resource=" + CONFIG.resource
    assert (await client.post("/token", content=duplicate,
        headers={"Content-Type": "application/x-www-form-urlencoded"})).status_code == 400
    valid = await exchange(client, info, code)
    assert valid.status_code == 200, valid.text
    # Valid client + valid PKCE replay revokes the grant; wrong PKCE above did not.
    replay = await exchange(client, info, code)
    assert replay.status_code == 400
    assert await provider.verify_token(valid.json()["access_token"]) is None

    for target in ["https://evil.example/callback", CALLBACK + "?extra=1"]:
        response = await client.post("/register", json={"redirect_uris": [target], "scope": READ_SCOPE})
        assert response.status_code == 400
    assert (await client.post("/register", json={"redirect_uris": [CALLBACK],
        "token_endpoint_auth_method": "client_secret_basic", "scope": READ_SCOPE})).status_code == 400


async def test_sdk_error_callback_includes_exact_issuer(hosted):
    client, _, _, _ = hosted
    info = await register(client)
    response = await client.get("/authorize", params={"client_id": info["client_id"], "redirect_uri": CALLBACK,
        "response_type": "code", "resource": "https://wrong.example/mcp", "scope": READ_SCOPE,
        "state": "state-one", "code_challenge": CHALLENGE, "code_challenge_method": "S256"})
    assert response.status_code == 303
    fields = parse_qs(urlsplit(response.headers["location"]).query)
    assert fields["error"] == ["invalid_target"]
    assert fields["iss"] == [CONFIG.issuer] and fields["state"] == ["state-one"]


async def test_consent_requires_cookie_origin_and_actual_boolean(hosted):
    client, _, _, _ = hosted
    info = await register(client)
    request_id, _ = await pending(client, info)
    body = {"request": request_id, "approved": True}
    assert (await client.post("/oauth/consent", json=body)).status_code == 403
    assert (await client.post("/oauth/consent", json=body, headers={"Origin": "https://evil.example"})).status_code == 403
    assert (await client.post("/oauth/consent", json={**body, "approved": "false"},
        headers={"Origin": CONFIG.issuer})).status_code == 400
    correct_cookie = dict(client.cookies)
    client.cookies.clear()
    assert (await client.post("/oauth/consent", json=body, headers={"Origin": CONFIG.issuer,
        "Authorization": "Bearer " + SESSION})).status_code == 400
    client.cookies.update(correct_cookie)
    denied = await client.post("/oauth/consent", json={**body, "approved": False}, headers={"Origin": CONFIG.issuer})
    fields = parse_qs(urlsplit(denied.json()["redirect_uri"]).query)
    assert fields["error"] == ["access_denied"] and fields["iss"] == [CONFIG.issuer]


async def test_concurrent_code_and_refresh_have_one_successor_and_reuse_revokes(hosted):
    client, provider, _, store = hosted
    info = await register(client)
    request_id, _ = await pending(client, info)
    code = await approve(client, request_id)
    results = await asyncio.gather(*(exchange(client, info, code) for _ in range(4)))
    assert sorted(r.status_code for r in results) == [200, 400, 400, 400]
    with sqlite3.connect(store.path) as db:
        assert dict(db.execute("select kind,count(*) from oauth_records group by kind"))["access"] == 1
    winner = next(r.json() for r in results if r.status_code == 200)
    assert await provider.verify_token(winner["access_token"]) is None

    info, tokens, _, _ = await linked(client)
    body = {**credentials(info), "grant_type": "refresh_token", "resource": CONFIG.resource,
            "refresh_token": tokens["refresh_token"]}
    results = await asyncio.gather(*(client.post("/token", data=body) for _ in range(4)))
    assert sorted(r.status_code for r in results) == [200, 400, 400, 400]
    winner = next(r.json() for r in results if r.status_code == 200)
    assert await provider.verify_token(winner["access_token"]) is None
    assert await provider.verify_token(tokens["access_token"]) is None


async def test_account_client_revocation_and_outage_apply_to_every_call(hosted):
    client, provider, accounts, store = hosted
    info, tokens, _, _ = await linked(client)
    accounts.unavailable = True
    response = await mcp(client, tokens["access_token"], "tools/list")
    assert response.status_code == 503 and response.headers["retry-after"] == "2"
    accounts.unavailable = False
    accounts.active = False
    assert (await mcp(client, tokens["access_token"], "tools/list")).status_code == 401
    accounts.active = True
    key = record_key("client", info["client_id"])
    row = await store.get(key)
    await store.commit({key: row.revision}, {key: {**row.payload, "revoked_at": int(time.time())}})
    assert await provider.verify_token(tokens["access_token"]) is None


async def test_expiry_during_account_verification_cannot_commit(hosted):
    client, provider, accounts, store = hosted
    info = await register(client)
    request_id, _ = await pending(client, info)
    async def delayed_session(_):
        # Simulates DB time passing while external account verification is awaited.
        with sqlite3.connect(store.path) as db:
            db.execute("update oauth_records set payload=json_set(payload,'$.expires_at',1) where kind='request'")
        return OWNER
    accounts.verify_session = delayed_session
    response = await client.post("/oauth/consent", headers={"Origin": CONFIG.issuer,
        "Authorization": "Bearer " + SESSION}, json={"request": request_id, "approved": True})
    assert response.status_code == 400
    with sqlite3.connect(store.path) as db:
        assert db.execute("select count(*) from oauth_records where kind='grant'").fetchone()[0] == 0


@pytest.mark.parametrize("bad", [None, True, False, "1", 1.0, 2])
async def test_both_store_adapters_reject_bad_schema_before_writing(tmp_path, bad):
    async def never(_):
        raise AssertionError("Invalid payload reached RPC")
    async with httpx.AsyncClient(transport=httpx.MockTransport(never)) as http:
        for store in [SQLiteAuthStore(tmp_path / "invalid.db"), RpcAuthStore("https://db.example", "server-key", http)]:
            key = record_key("access", "bad")
            with pytest.raises(ValueError):
                await store.commit({key: None}, {key: {"schema_version": bad}})
            with pytest.raises(ValueError):
                await store.commit({key: True}, {key: {"schema_version": 1}})


async def test_store_expiry_conflict_rollback_and_capacity(tmp_path):
    store = SQLiteAuthStore(tmp_path / "store.db")
    key = record_key("code", "expired")
    await store.commit({key: None}, {key: {"schema_version": 1, "expires_at": 1}})
    child = record_key("access", "child")
    assert not await store.commit({key: 1, child: None},
        {key: {"schema_version": 1, "expires_at": int(time.time())+600}, child: {"schema_version": 1}},
        require_unexpired=frozenset({key}))
    assert await store.get(child) is None
    for i in range(40):
        key = record_key("request", str(i))
        await store.commit({key: None}, {key: {"schema_version": 1, "client_id": "bounded"}})
    key = record_key("request", "41")
    with pytest.raises(AuthenticationUnavailable, match="capacity"):
        await store.commit({key: None, child: None}, {child: {"schema_version": 1},
            key: {"schema_version": 1, "client_id": "bounded"}})
    assert await store.get(child) is None


async def test_supabase_account_authority_key_handling_role_mfa_and_outages():
    public = jwt.encode({"role": "anon"}, "isolated-test-signature-key-at-least-32-bytes", algorithm="HS256")
    claims = {"sub": OWNER, "role": "authenticated", "iss": "https://accounts.example/auth/v1", "aal": "aal1"}
    session = jwt.encode(claims, "isolated-signature-verified-by-mock-auth", algorithm="HS256")
    user = {"id": OWNER, "role": "authenticated", "email_confirmed_at": "2026-01-01T00:00:00Z"}
    state = {"status": 200, "user": user}
    def respond(request):
        if "/admin/" in request.url.path:
            assert "authorization" not in request.headers
        return httpx.Response(state["status"], json=state["user"])
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        authority = SupabaseAccountAuthority("https://accounts.example", public, "sb_secret_private", http)
        assert await authority.verify_session(session) == OWNER
        assert await authority.is_active(OWNER)
        state["user"] = {**user, "factors": [{"status": "verified"}]}
        assert await authority.verify_session(session) is None
        elevated = jwt.encode({**claims, "aal": "aal2"}, "isolated-signature-verified-by-mock-auth", algorithm="HS256")
        assert await authority.verify_session(elevated) == OWNER
        state["user"] = {**user, "role": "service_role"}
        assert not await authority.is_active(OWNER)
        state["status"] = 401
        assert await authority.verify_session(session) is None
        with pytest.raises(AuthenticationUnavailable):
            await authority.is_active(OWNER)
        for private in ["sb_secret_this_must_never_enter_html", jwt.encode({"role": "service_role"}, "isolated-test-signature-key-at-least-32-bytes", algorithm="HS256")]:
            with pytest.raises(ValueError):
                SupabaseAccountAuthority("https://accounts.example", private, "server-key", http)