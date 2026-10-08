from __future__ import annotations

import json
import re
import time
from urllib.parse import urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from core.project_recall import READ_SCOPE, ProjectRecallService
from test_project_recall import OWNER, OTHER, MEDIA_SHA, STORY_SHA, Repository
from morpheus_chatgpt.auth import OAuthConfiguration, OAuthTokenVerifier
from morpheus_chatgpt.bootstrap import create_app
from morpheus_chatgpt.server import create_server, http_app


@pytest.fixture
async def setup(monkeypatch):
    config = OAuthConfiguration('https://issuer.example', 'https://mcp.example/mcp',
                           'https://issuer.example/jwks', frozenset({'chatgpt-test'}))
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key()))
    public_jwk.update(kid='test-key', use='sig', alg='RS256')
    issuer_http = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"keys": [public_jwk]})))
    verifier = OAuthTokenVerifier(config, issuer_http)
    repository = Repository()

    def token(**changes):
        now = int(time.time())
        claims = {'iss': config.issuer, 'aud': config.resource, 'sub': OWNER,
                  'client_id': 'chatgpt-test', 'scope': READ_SCOPE,
                  'iat': now, 'exp': now + 900, 'role': 'authenticated'}
        claims.update(changes)
        return jwt.encode(claims, private, algorithm='RS256', headers={'kid': 'test-key'})

    try:
        yield config, verifier, repository, token, private
    finally:
        await issuer_http.aclose()


async def test_verified_subject_is_resource_bound(setup):
    config, verifier, _, token, _ = setup
    result = await verifier.verify_token(token())
    assert result.subject == OWNER
    assert result.resource == config.resource
    assert result.claims == {'iss': config.issuer}


@pytest.mark.parametrize('changes', [
    {'iss': 'https://different.example'}, {'aud': 'authenticated'},
    {'aud': ['https://mcp.example/mcp', 'authenticated']},
    {'client_id': 'unregistered-client'}, {'scope': 'openid'},
    {'scope': [READ_SCOPE]}, {'sub': 'not-a-user'},
    {'exp': 1}, {'iat': 9_999_999_999, 'exp': 10_000_000_000},
    {'exp': int(time.time()) + 7200}, {'role': 'service_role'}, {'role': 'anon'},
])
async def test_unsafe_tokens_are_rejected(setup, changes):
    _, verifier, _, token, _ = setup
    assert await verifier.verify_token(token(**changes)) is None


async def test_no_api_key_fallback_or_unsigned_token(setup):
    _, verifier, _, _, _ = setup
    assert await verifier.verify_token('backend-service-key') is None
    assert await verifier.verify_token(jwt.encode({'sub': OWNER}, key='', algorithm='none')) is None


async def test_unknown_kid_and_signature_are_rejected(setup):
    _, verifier, _, token, private = setup
    claims = jwt.decode(token(), options={'verify_signature': False})
    wrong_kid = jwt.encode(claims, private, algorithm='RS256', headers={'kid': 'unknown'})
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    wrong_signature = jwt.encode(claims, other_key, algorithm='RS256', headers={'kid': 'test-key'})
    assert await verifier.verify_token(wrong_kid) is None
    assert await verifier.verify_token(wrong_signature) is None


async def test_http_discovery_tools_authorization_and_replay(setup):
    config, verifier, repository, token, _ = setup
    server = create_server(config, ProjectRecallService(repository), verifier)
    app = http_app(server, config)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='https://mcp.example') as client:
            payload = {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                       'params': {'protocolVersion': '2025-11-25', 'capabilities': {},
                                  'clientInfo': {'name': 'read-proof', 'version': '1'}}}
            headers = {'Accept': 'application/json, text/event-stream'}
            denied = await client.post('/mcp', json=payload, headers=headers)
            assert denied.status_code == 401
            metadata_url = re.search(r'resource_metadata="([^"]+)"', denied.headers['www-authenticate']).group(1)
            metadata = await client.get(urlsplit(metadata_url).path)
            assert metadata.status_code == 200
            assert metadata.json()['resource'] == config.resource
            assert metadata.json()['authorization_servers'] == [config.issuer]
            assert metadata.json()['scopes_supported'] == [READ_SCOPE]

            headers['Authorization'] = 'Bearer ' + token()
            initialized = await client.post('/mcp', json=payload, headers=headers)
            assert initialized.status_code == 200, initialized.text
            version = initialized.json()['result']['protocolVersion']
            headers['MCP-Protocol-Version'] = version

            async def call(method, params=None, who=None):
                h = dict(headers)
                if who is not None:
                    h['Authorization'] = 'Bearer ' + token(sub=who)
                response = await client.post('/mcp', headers=h, json={
                    'jsonrpc': '2.0', 'id': 2, 'method': method, 'params': params or {},
                })
                assert response.status_code == 200, response.text
                return response.json()['result']

            tools = (await call('tools/list'))['tools']
            assert {t['name'] for t in tools} == {
                'morpheus_connected_account', 'morpheus_list_projects', 'morpheus_get_project', 'morpheus_list_assets',
                'morpheus_read_story_snapshot', 'morpheus_deliver_media',
            }
            for tool in tools:
                assert tool['annotations']['readOnlyHint'] is True
                assert tool['annotations']['destructiveHint'] is False
                assert tool['_meta']['securitySchemes'][0]['scopes'] == [READ_SCOPE]
                assert not {'owner_user_id', 'user_id', 'storage_object_path', 'access_token'}.intersection(tool['inputSchema']['properties'])

            project_call = {'name': 'morpheus_get_project', 'arguments': {'project_id': 'project-one'}}
            first = await call('tools/call', project_call)
            replay = await call('tools/call', project_call)
            assert first['structuredContent'] == replay['structuredContent']
            assert first['structuredContent']['project']['name'] == 'River'
            forbidden = await call('tools/call', project_call, who=OTHER)
            assert forbidden['isError'] is True
            assert 'project_not_found' in str(forbidden['content'])

            story = await call('tools/call', {'name': 'morpheus_read_story_snapshot', 'arguments': {
                'project_id': 'project-one', 'asset_id': 'story-one', 'expected_sha256': STORY_SHA,
            }})
            assert 'The river remembers.' in story['structuredContent']['text']
            media = await call('tools/call', {'name': 'morpheus_deliver_media', 'arguments': {
                'project_id': 'project-one', 'asset_id': 'media-one', 'expected_sha256': MEDIA_SHA,
            }})
            assert media['structuredContent']['expires_in_seconds'] == 300
            assert not any('dispatch' in str(c) or 'purchase' in str(c) for c in repository.calls)

            expired = dict(headers, Authorization='Bearer ' + token(exp=1))
            denied_again = await client.post('/mcp', json=payload, headers=expired)
            assert denied_again.status_code == 401  # Every HTTP call revalidates; no session shortcut.
            evil = dict(headers, Origin='https://evil.example')
            bad_origin = await client.post('/mcp', json=payload, headers=evil)
            assert bad_origin.status_code in {400, 403, 421}


async def test_backend_error_never_leaks_internal_secret(setup):
    config, verifier, repository, token, _ = setup

    async def broken(*args):
        raise RuntimeError('SECRET-backend-key filesystem=C:/private/internal')

    repository.get_owned_project = broken
    app = http_app(create_server(config, ProjectRecallService(repository), verifier), config)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='https://mcp.example') as client:
            response = await client.post('/mcp', headers={
                'Authorization': 'Bearer ' + token(), 'Accept': 'application/json, text/event-stream',
                'MCP-Protocol-Version': '2025-11-25',
            }, json={'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                     'params': {'name': 'morpheus_get_project', 'arguments': {'project_id': 'project-one'}}})
            assert 'SECRET-backend-key' not in response.text
            assert 'C:/private/internal' not in response.text
            assert 'recall_backend_unavailable' in response.text


def test_missing_oauth_configuration_fails_closed(monkeypatch):
    monkeypatch.delenv('MORPHEUSWIRE_MCP_ISSUER', raising=False)
    monkeypatch.setenv('SUPABASE_SERVICE_ROLE_KEY', 'not-a-caller-identity')
    with pytest.raises(RuntimeError, match='OAuth resource configuration is incomplete'):
        create_app()


async def test_issuer_outage_is_retryable_http_503(setup):
    from urllib.parse import urlsplit
    config, verifier, repository, token, _ = setup
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503))) as offline_issuer:
        verifier.http = offline_issuer
        app = http_app(create_server(config, ProjectRecallService(repository), verifier), config)
        origin = urlsplit(config.resource)._replace(path="", query="", fragment="").geturl()
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=origin) as client:
                result = await client.post("/mcp", headers={"Authorization": "Bearer " + token(), "Accept": "application/json, text/event-stream"},
                                           json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    assert result.status_code == 503
    assert result.headers["retry-after"] == "2"
    assert result.json() == {"error": "authentication_backend_unavailable"}
    assert repository.calls == []