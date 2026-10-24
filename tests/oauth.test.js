import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../src/core/app.js';
import { challenge, nonce } from '../src/core/db.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { mcpService, sdkService, stack } from './stack.js';

const json = async (url, options = {}) => {
  const r = await fetch(url, { redirect: 'manual', ...options, headers: { 'content-type': 'application/json', ...(options.headers || {}) } });
  return { status: r.status, headers: r.headers, body: await r.json().catch(() => null) };
};
const home = { origin: 'https://home.test' };

async function authorize(s, client, verifier, redirect) {
  const q = new URLSearchParams({ client_id: client, redirect_uri: redirect, resource: 'https://plugin.test/mcp?client=gemini', response_type: 'code', state: 'st', code_challenge: challenge(verifier), code_challenge_method: 'S256', scope: 'projects:read projects:write' });
  const r = await fetch(s.url + '/authorize?' + q, { redirect: 'manual' });
  assert.equal(r.status, 302);
  const location = new URL(r.headers.get('location').replace('#/', ''));
  assert.equal(location.origin, 'https://home.test');
  return location.searchParams.get('request');
}

test('open registration on the general service; allowlist on the sdk service', async () => {
  const s = await stack(), sdk = await stack({ service: sdkService });
  try {
    for (const uri of ['https://agent.example/callback', 'http://localhost:7777/oauth/callback']) {
      assert.equal((await json(s.url + '/register', { method: 'POST', body: JSON.stringify({ client_name: 'gemini-cli', redirect_uris: [uri] }) })).status, 201);
    }
    assert.equal((await json(s.url + '/register', { method: 'POST', body: JSON.stringify({ redirect_uris: ['http://evil.example/cb'] }) })).status, 400);
    assert.equal((await json(sdk.url + '/oauth/register', { method: 'POST', body: JSON.stringify({ redirect_uris: ['https://agent.example/callback'] }) })).status, 400);
    assert.equal((await json(sdk.url + '/oauth/register', { method: 'POST', body: JSON.stringify({ redirect_uris: 'not-a-list' }) })).body.error, 'invalid_client_metadata');
    const ok = await json(sdk.url + '/oauth/register', { method: 'POST', body: JSON.stringify({ client_name: 'Claude', redirect_uris: ['https://claude.ai/api/mcp/auth_callback'], token_endpoint_auth_method: 'client_secret_post' }) });
    assert.deepEqual([ok.status, ok.body.token_endpoint_auth_method], [201, 'none']);
    const meta = (await json(sdk.url + '/.well-known/oauth-authorization-server')).body;
    assert.deepEqual(meta.code_challenge_methods_supported, ['S256']);
  } finally { await s.close(); await sdk.close(); }
});

test('consent once, then the early exit: same client, same access, no second consent and no duplicate connection', async () => {
  const s = await stack();
  try {
    const redirect = 'http://localhost:7777/oauth/callback';
    const client = (await json(s.url + '/register', { method: 'POST', body: JSON.stringify({ client_name: 'gemini-cli', redirect_uris: [redirect] }) })).body.client_id;
    const verifier = nonce();
    const first = await authorize(s, client, verifier, redirect);

    const details = (await json(s.url + '/oauth/requests/' + first, { headers: { ...home, authorization: 'Bearer session-0' } })).body;
    assert.deepEqual([details.client_name, details.redirect_host, details.prior_approval], ['gemini-cli', 'localhost:7777', false]);
    assert.equal((await json(s.url + '/oauth/requests/' + first, { headers: { origin: 'https://evil.test' } })).status, 403);

    const consent = (await json(s.url + '/oauth/consent', { method: 'POST', headers: { ...home, authorization: 'Bearer session-0' }, body: JSON.stringify({ request: first, decision: 'allow' }) })).body;
    const back = new URL(consent.redirect);
    assert.deepEqual([back.origin, back.searchParams.get('state'), back.searchParams.get('iss')], ['http://localhost:7777', 'st', 'https://plugin.test']);

    const form = (body) => fetch(s.url + '/token', { method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded' }, body: new URLSearchParams(body) }).then(async r => ({ status: r.status, body: await r.json() }));
    const bad = await form({ grant_type: 'authorization_code', client_id: client, code: back.searchParams.get('code'), redirect_uri: redirect, code_verifier: nonce(), resource: 'https://plugin.test/mcp' });
    assert.deepEqual([bad.status, bad.body.error], [400, 'invalid_grant']);

    // The early exit: a second authorization for the same client reports prior approval to the homepage.
    const second = await authorize(s, client, verifier, redirect);
    const again = (await json(s.url + '/oauth/requests/' + second, { headers: { ...home, authorization: 'Bearer session-0' } })).body;
    assert.equal(again.prior_approval, true);
    assert.equal((await json(s.url + '/oauth/requests/' + second, { headers: home })).body.prior_approval, false);
    const auto = (await json(s.url + '/oauth/consent', { method: 'POST', headers: { ...home, authorization: 'Bearer session-0' }, body: JSON.stringify({ request: second, decision: 'allow' }) })).body;
    const code = new URL(auto.redirect).searchParams.get('code');
    const tokens = await form({ grant_type: 'authorization_code', client_id: client, code, redirect_uri: redirect, code_verifier: verifier, resource: 'https://plugin.test/mcp?client=gemini' });
    assert.equal(tokens.status, 200);

    const connections = (await json(s.url + '/oauth/connections', { headers: { ...home, authorization: 'Bearer session-0' } })).body.connections;
    assert.equal(connections.filter(c => c.client_name === 'gemini-cli').length, 1);

    const r = await fetch(s.url + '/mcp?client=gemini', { method: 'POST', headers: { 'content-type': 'application/json', accept: 'application/json, text/event-stream', authorization: 'Bearer ' + tokens.body.access_token }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'raise_flag', arguments: { project_id: 'project_julie', kind: 'test_flag', message: 'Connected.' } } }) });
    const listed = await r.json();
    assert.match(listed.result.content[0].text, /held/);
    const media = await fetch(s.url + '/mcp', { method: 'POST', headers: { 'content-type': 'application/json', accept: 'application/json, text/event-stream', authorization: 'Bearer ' + tokens.body.access_token }, body: JSON.stringify({ jsonrpc: '2.0', id: 2, method: 'tools/call', params: { name: 'link_node_media', arguments: { project_id: 'project_julie', idempotency_key: 'scope-check-1', media_id: 'media_' + '0'.repeat(32), node: 'character_julie', role: 'reference' } } }) }).then(x => x.json());
    assert.equal(media.result.isError, true);
    assert.match(media.result._meta['mcp/www_authenticate'][0], /insufficient_scope/);

    const refreshed = await form({ grant_type: 'refresh_token', client_id: client, refresh_token: tokens.body.refresh_token });
    assert.equal(refreshed.status, 200);
    const replay = await form({ grant_type: 'refresh_token', client_id: client, refresh_token: tokens.body.refresh_token });
    assert.deepEqual([replay.status, replay.body.error], [400, 'invalid_grant']);
  } finally { await s.close(); }
});

test('shared-token mode: the local token endpoint refuses grants so stale clients re-sign in; non-shared mode still refreshes', async t => {
  const s = await stack(); t.after(s.close);
  const sa = await fakeStoryAtom(); t.after(sa.close);
  // The same database behind a second app in shared-token mode (Story Atom configured).
  const shared = createApp({ env: { PUBLIC_ORIGIN: 'https://plugin.test', HOMEPAGE_ORIGIN: 'https://home.test', NODE_ENV: 'test', SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token }, service: mcpService, repo: s.repo });
  const sharedServer = await new Promise(r => { const server = shared.listen(0, '127.0.0.1', () => r(server)); });
  t.after(() => new Promise(r => sharedServer.close(r)));
  const sharedUrl = 'http://127.0.0.1:' + sharedServer.address().port;
  const form = (base, body) => fetch(base + '/token', { method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded' }, body: new URLSearchParams(body) }).then(async r => ({ status: r.status, body: await r.json() }));

  const redirect = 'http://localhost:7777/oauth/callback';
  const client = (await json(s.url + '/register', { method: 'POST', body: JSON.stringify({ client_name: 'grok', redirect_uris: [redirect] }) })).body.client_id;
  const verifier = nonce();
  const request = await authorize(s, client, verifier, redirect);
  const consent = (await json(s.url + '/oauth/consent', { method: 'POST', headers: { ...home, authorization: 'Bearer session-0' }, body: JSON.stringify({ request, decision: 'allow' }) })).body;
  const code = new URL(consent.redirect).searchParams.get('code');

  const refused = await form(sharedUrl, { grant_type: 'authorization_code', client_id: client, code, redirect_uri: redirect, code_verifier: verifier, resource: 'https://plugin.test/mcp' });
  assert.deepEqual([refused.status, refused.body], [400, { error: 'invalid_grant' }]);

  // The refusal did not spend the code: the local exchange still issues tokens.
  const tokens = await form(s.url, { grant_type: 'authorization_code', client_id: client, code, redirect_uri: redirect, code_verifier: verifier, resource: 'https://plugin.test/mcp' });
  assert.equal(tokens.status, 200);
  const refreshed = await form(s.url, { grant_type: 'refresh_token', client_id: client, refresh_token: tokens.body.refresh_token });
  assert.equal(refreshed.status, 200);

  // A stale client in shared mode is refused with no tokens issued, and its refresh token stays unspent.
  const stale = await form(sharedUrl, { grant_type: 'refresh_token', client_id: client, refresh_token: refreshed.body.refresh_token });
  assert.deepEqual([stale.status, stale.body], [400, { error: 'invalid_grant' }]);
  const still = await form(s.url, { grant_type: 'refresh_token', client_id: client, refresh_token: refreshed.body.refresh_token });
  assert.equal(still.status, 200);
});

test('shared-token mode: sign-in metadata and authorize/register point to the shared server; non-shared mode unchanged', async t => {
  const s = await stack(); t.after(s.close);
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const shared = createApp({ env: { PUBLIC_ORIGIN: 'https://plugin.test', HOMEPAGE_ORIGIN: 'https://home.test', NODE_ENV: 'test', SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token }, service: mcpService, repo: s.repo });
  const sharedServer = await new Promise(r => { const server = shared.listen(0, '127.0.0.1', () => r(server)); });
  t.after(() => new Promise(r => sharedServer.close(r)));
  const sharedUrl = 'http://127.0.0.1:' + sharedServer.address().port;
  const get = (url) => fetch(url, { redirect: 'manual' });

  const meta = await get(sharedUrl + '/.well-known/oauth-authorization-server');
  assert.deepEqual([meta.status, meta.headers.get('location')], [302, 'https://home.test/.well-known/oauth-authorization-server']);
  const metaAlias = await get(sharedUrl + '/.well-known/oauth-authorization-server/mcp');
  assert.deepEqual([metaAlias.status, metaAlias.headers.get('location')], [302, 'https://home.test/.well-known/oauth-authorization-server']);

  const authorize = await get(sharedUrl + '/oauth/authorize?client_id=abc&state=s%20t&code_challenge=xyz&scope=projects%3Aread');
  assert.deepEqual([authorize.status, authorize.headers.get('location')], [302, 'https://home.test/oauth/authorize?client_id=abc&state=s%20t&code_challenge=xyz&scope=projects%3Aread']);
  const authorizeAlias = await get(sharedUrl + '/authorize?client_id=abc');
  assert.equal(authorizeAlias.headers.get('location'), 'https://home.test/authorize?client_id=abc');

  const register = await fetch(sharedUrl + '/oauth/register', { method: 'POST', redirect: 'manual', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ client_name: 'grok', redirect_uris: ['http://localhost:7777/oauth/callback'] }) });
  assert.deepEqual([register.status, register.headers.get('location')], [307, 'https://home.test/oauth/register']);

  // Non-shared mode keeps serving its own metadata and sign-in routes.
  const local = await get(s.url + '/.well-known/oauth-authorization-server');
  assert.equal(local.status, 200);
  const body = await local.json();
  assert.equal(body.token_endpoint, body.issuer + '/oauth/token');
  assert.equal((await get(s.url + '/oauth/authorize?client_id=abc')).status, 400);
});
