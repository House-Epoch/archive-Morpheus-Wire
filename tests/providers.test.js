import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash, randomBytes } from 'node:crypto';
import { createServer } from 'node:http';
import { discovery, providerById, sealer } from '../src/core/providers.js';
import { stack } from './stack.js';

const KEY = randomBytes(32).toString('base64');
const home = { origin: 'https://home.test', authorization: 'Bearer session-0' };

// A local stand-in for a provider: discovery, dynamic registration, authorize, token (PKCE, refresh) and MCP.
async function fakeProvider() {
  const codes = new Map(), seen = { registered: 0, refreshes: 0, authorize: null };
  let access = 'at-1';
  const server = createServer(async (req, res) => {
    const url = new URL(req.url, 'http://x');
    let body = '';
    for await (const chunk of req) body += chunk;
    const send = (status, data, headers = {}) => { res.writeHead(status, { 'content-type': 'application/json', ...headers }); res.end(JSON.stringify(data)); };
    if (url.pathname === '/register') { seen.registered++; return send(201, { client_id: 'fake-client', redirect_uris: JSON.parse(body).redirect_uris }); }
    if (url.pathname === '/authorize') {
      seen.authorize = Object.fromEntries(url.searchParams);
      const code = 'code-' + randomBytes(4).toString('hex');
      codes.set(code, url.searchParams.get('code_challenge'));
      res.writeHead(302, { location: url.searchParams.get('redirect_uri') + '?code=' + code + '&state=' + url.searchParams.get('state') });
      return res.end();
    }
    if (url.pathname === '/token') {
      const p = new URLSearchParams(body);
      if (p.get('grant_type') === 'authorization_code') {
        const expected = codes.get(p.get('code'));
        codes.delete(p.get('code'));
        if (!expected || createHash('sha256').update(p.get('code_verifier') || '').digest('base64url') !== expected) return send(400, { error: 'invalid_grant' });
        return send(200, { access_token: access, refresh_token: 'rt-1', expires_in: 3600, scope: 'api:read_write' });
      }
      if (p.get('grant_type') === 'refresh_token' && p.get('refresh_token') === 'rt-1') { seen.refreshes++; access = 'at-2'; return send(200, { access_token: 'at-2', expires_in: 3600 }); }
      return send(400, { error: 'invalid_grant' });
    }
    if (url.pathname === '/mcp') {
      if (req.headers.authorization !== 'Bearer ' + access) return send(401, { error: 'invalid_token' });
      const message = JSON.parse(body);
      if (!message.id) { res.writeHead(202); return res.end(); }
      const result = message.method === 'initialize' ? { protocolVersion: '2025-06-18', serverInfo: { name: 'fake-runway' }, capabilities: {} } : { tools: [{ name: 'generate_video' }] };
      // Answer as one SSE message, like real Streamable HTTP servers often do.
      res.writeHead(200, { 'content-type': 'text/event-stream', 'mcp-session-id': 's-1' });
      return res.end('event: message\ndata: ' + JSON.stringify({ jsonrpc: '2.0', id: message.id, result }) + '\n\n');
    }
    send(404, {});
  });
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const base = 'http://127.0.0.1:' + server.address().port;
  const discover = async () => ({ resource: base + '/mcp', issuer: base, as: { authorization_endpoint: base + '/authorize', token_endpoint: base + '/token', registration_endpoint: base + '/register' } });
  return { base, discover, seen, close: () => new Promise(r => server.close(r)) };
}

test('sealed tokens round-trip and need the key', () => {
  const s = sealer(KEY);
  const sealed = s.seal('secret-token');
  assert.ok(!sealed.includes('secret-token'));
  assert.equal(s.open(sealed), 'secret-token');
  assert.throws(() => sealer(randomBytes(32).toString('base64')).open(sealed));
  assert.equal(sealer(undefined).ready, false);
});

test('discovery follows protected-resource metadata to the first authorization server', async () => {
  const docs = {
    'https://mcp.higgsfield.ai/.well-known/oauth-protected-resource/mcp': { resource: 'https://mcp.higgsfield.ai/mcp', authorization_servers: ['https://clerk.higgsfield.ai', 'https://fnf-device-auth.higgsfield.ai'] },
    'https://clerk.higgsfield.ai/.well-known/oauth-authorization-server': { issuer: 'https://clerk.higgsfield.ai', authorization_endpoint: 'https://clerk.higgsfield.ai/oauth/authorize', token_endpoint: 'https://clerk.higgsfield.ai/oauth/token', registration_endpoint: 'https://clerk.higgsfield.ai/oauth/register' },
  };
  const d = await discovery({ fetchJson: async url => { if (!docs[url]) throw Error('404 ' + url); return docs[url]; } })(providerById('higgsfield'));
  assert.equal(d.issuer, 'https://clerk.higgsfield.ai');
  assert.equal(d.resource, 'https://mcp.higgsfield.ai/mcp');
});

test('connect a media provider: start, provider sign-in, callback, check, refresh, list, disconnect', async () => {
  const fake = await fakeProvider();
  const s = await stack({ env: { PROVIDER_TOKEN_KEY: KEY }, discover: fake.discover });
  try {
    const start = await fetch(s.url + '/providers/runway/start', { method: 'POST', headers: home }).then(r => r.json());
    const authorize = new URL(start.url);
    assert.equal(authorize.searchParams.get('code_challenge_method'), 'S256');
    assert.equal(authorize.searchParams.get('resource'), fake.base + '/mcp');
    assert.equal(authorize.searchParams.get('redirect_uri'), 'https://plugin.test/providers/runway/callback');
    assert.equal(fake.seen.registered, 1);

    // The provider signs the person in and redirects to our callback (rewritten to this test server).
    const back = new URL((await fetch(start.url, { redirect: 'manual' })).headers.get('location'));
    const callback = s.url + back.pathname + back.search;
    const done = await fetch(callback, { redirect: 'manual' });
    assert.equal(done.headers.get('location'), 'https://home.test/#/connectors?tab=media&provider=runway&status=connected');
    const replay = await fetch(callback, { redirect: 'manual' });
    assert.match(replay.headers.get('location'), /status=error&reason=invalid_state/);

    const row = (await s.db.query("select access_enc,refresh_enc from public.mwcp_provider_connections")).rows[0];
    assert.ok(row.access_enc && !row.access_enc.includes('at-1') && !row.refresh_enc.includes('rt-1'), 'tokens are sealed at rest');

    const list = await fetch(s.url + '/providers/connections', { headers: home }).then(r => r.json());
    assert.equal(list.configured, true);
    assert.equal(list.providers.find(p => p.id === 'runway').connection.provider, 'runway');
    assert.equal(list.providers.find(p => p.id === 'higgsfield').connection, null);

    assert.deepEqual(await fetch(s.url + '/providers/runway/check', { headers: home }).then(r => r.json()), { provider: 'runway', server: 'fake-runway', tools: ['generate_video'] });

    // An access token near expiry is refreshed before use.
    await s.db.query("update public.mwcp_provider_connections set expires_at=now()-interval '1 minute'");
    assert.deepEqual((await fetch(s.url + '/providers/runway/check', { headers: home }).then(r => r.json())).tools, ['generate_video']);
    assert.equal(fake.seen.refreshes, 1);

    // Agents see the connection through list_media_providers.
    const tool = await s.call('list_media_providers', {}, { client: 'gemini' });
    assert.match(tool.content[0].text, /\| Runway \| yes \| 1 \(generate_video\) \|/);
    assert.match(tool.content[0].text, /\| Higgsfield \| no \| — \|/);

    assert.deepEqual(await fetch(s.url + '/providers/runway/disconnect', { method: 'POST', headers: home }).then(r => r.json()), { provider: 'runway', removed: true });
    assert.equal((await fetch(s.url + '/providers/runway/check', { headers: home })).status, 404);
    assert.equal((await fetch(s.url + '/providers/runway/start', { method: 'POST', headers: { origin: 'https://evil.test', authorization: 'Bearer session-0' } })).status, 403);
    assert.equal((await fetch(s.url + '/providers/unknown/start', { method: 'POST', headers: home })).status, 404);
    const denied = await fetch(s.url + '/providers/runway/callback?error=access_denied', { redirect: 'manual' });
    assert.match(denied.headers.get('location'), /status=denied/);
  } finally { await s.close(); await fake.close(); }
});

test('the provider callback returns to the homepage address the sign-in started on', async () => {
  const fake = await fakeProvider();
  const s = await stack({ env: { PROVIDER_TOKEN_KEY: KEY, HOMEPAGE_ALLOWED_ORIGINS_JSON: '["https://www.home.test"]' }, discover: fake.discover });
  const startOn = async origin => {
    const start = await fetch(s.url + '/providers/runway/start', { method: 'POST', headers: { ...home, origin } }).then(r => r.json());
    const back = new URL((await fetch(start.url, { redirect: 'manual' })).headers.get('location'));
    return { callback: s.url + back.pathname + back.search, state: back.searchParams.get('state') };
  };
  try {
    const www = await startOn('https://www.home.test');
    assert.equal((await fetch(www.callback, { redirect: 'manual' })).headers.get('location'), 'https://www.home.test/#/connectors?tab=media&provider=runway&status=connected');

    const cancelled = await startOn('https://www.home.test');
    const denied = await fetch(s.url + '/providers/runway/callback?error=access_denied&state=' + cancelled.state, { redirect: 'manual' });
    assert.equal(denied.headers.get('location'), 'https://www.home.test/#/connectors?tab=media&provider=runway&status=denied&reason=access_denied');

    // An address that is no longer allowed falls back to the main homepage.
    const stale = await startOn('https://www.home.test');
    await s.db.query("update public.mwcp_provider_auth set return_origin='https://gone.test' where used_at is null");
    assert.match((await fetch(stale.callback, { redirect: 'manual' })).headers.get('location'), /^https:\/\/home\.test\/#\/connectors\?tab=media&provider=runway&status=connected$/);
  } finally { await s.close(); await fake.close(); }
});

test('without a token key the provider routes say so', async () => {
  const s = await stack();
  try {
    const r = await fetch(s.url + '/providers/runway/start', { method: 'POST', headers: home });
    assert.deepEqual([r.status, (await r.json()).error], [503, 'providers_not_configured']);
    assert.equal((await fetch(s.url + '/connection-catalog').then(r => r.json())).providers[0].configured, false);
  } finally { await s.close(); }
});

// wb7-mw-hf: the Studio's Higgsfield account routes. The balance is read with the person's own grant; the images are refused (501).
const BALANCE = 'https://fnf-api-gw.higgsfield.ai/fnf/developer/v2alpha/account/balance';
async function connectHiggsfield(s, fake) {
  const start = await fetch(s.url + '/providers/higgsfield/start', { method: 'POST', headers: home }).then(r => r.json());
  const back = new URL((await fetch(start.url, { redirect: 'manual' })).headers.get('location'));
  const done = await fetch(s.url + back.pathname + back.search, { redirect: 'manual' });
  assert.match(done.headers.get('location'), /provider=higgsfield&status=connected$/);
  assert.equal(fake.seen.registered, 1);
}
// Stubs only the account API; every other request (the test server, the fake provider) goes to the real fetch.
function stubBalance(t, reply) {
  const real = globalThis.fetch, seen = [];
  t.mock.method(globalThis, 'fetch', async (input, init = {}) => {
    const url = String(input?.url || input);
    if (!url.startsWith(BALANCE)) return real(input, init);
    seen.push({ url, authorization: new Headers(init.headers).get('authorization') });
    return reply(seen.length);
  });
  return seen;
}
const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

test('higgsfield: not connected is 409 on the balance and both image routes', async () => {
  const fake = await fakeProvider();
  const s = await stack({ env: { PROVIDER_TOKEN_KEY: KEY }, discover: fake.discover });
  try {
    for (const [method, path] of [['GET', '/providers/higgsfield/balance'], ['POST', '/providers/higgsfield/images'], ['GET', '/providers/higgsfield/images/req-1']]) {
      const r = await fetch(s.url + path, { method, headers: home });
      assert.deepEqual([r.status, await r.json()], [409, { error: 'provider_not_connected' }], path);
    }
    assert.equal((await fetch(s.url + '/providers/higgsfield/balance', { headers: { origin: 'https://evil.test', authorization: 'Bearer session-0' } })).status, 403);
    assert.equal((await fetch(s.url + '/providers/higgsfield/balance', { headers: { origin: home.origin } })).status, 401);
  } finally { await s.close(); await fake.close(); }
});

test('higgsfield: connected balance reads the account with the person\'s own grant; images are 501', async t => {
  const fake = await fakeProvider();
  const s = await stack({ env: { PROVIDER_TOKEN_KEY: KEY }, discover: fake.discover });
  try {
    await connectHiggsfield(s, fake);
    const seen = stubBalance(t, () => json(200, { credits: 42 }));
    assert.deepEqual(await fetch(s.url + '/providers/higgsfield/balance', { headers: home }).then(r => r.json()), { credits: 42 });
    assert.deepEqual(seen.map(x => x.authorization), ['Bearer at-1'], 'Bearer is the stored OAuth access token');
    for (const [method, path] of [['POST', '/providers/higgsfield/images'], ['GET', '/providers/higgsfield/images/req-1']]) {
      const r = await fetch(s.url + path, { method, headers: home });
      assert.deepEqual([r.status, await r.json()], [501, { error: 'higgsfield_image_oauth_not_supported' }], path);
    }
    assert.equal(seen.length, 1, 'the image routes never reach the account API');
  } finally { await s.close(); await fake.close(); }
});

test('higgsfield: an expired grant is refreshed before the balance read; a revoked grant asks to reconnect; bad upstream is 502', async t => {
  const fake = await fakeProvider();
  const s = await stack({ env: { PROVIDER_TOKEN_KEY: KEY }, discover: fake.discover });
  try {
    await connectHiggsfield(s, fake);
    await s.db.query("update public.mwcp_provider_connections set expires_at=now()-interval '1 minute' where provider='higgsfield'");
    const seen = stubBalance(t, () => json(200, { credits: 7 }));
    assert.deepEqual(await fetch(s.url + '/providers/higgsfield/balance', { headers: home }).then(r => r.json()), { credits: 7 });
    assert.deepEqual(seen.map(x => x.authorization), ['Bearer at-2'], 'the refreshed token is the one sent');
    assert.equal(fake.seen.refreshes, 1);

    const revoked = stubBalance(t, () => json(401, { error: 'invalid_token' }));
    const r1 = await fetch(s.url + '/providers/higgsfield/balance', { headers: home });
    assert.deepEqual([r1.status, await r1.json()], [409, { error: 'provider_reconnect_required' }]);
    assert.equal(revoked.length, 1);

    stubBalance(t, () => json(200, { balance: 'no credits field' }));
    const r2 = await fetch(s.url + '/providers/higgsfield/balance', { headers: home });
    assert.deepEqual([r2.status, await r2.json()], [502, { error: 'provider_unavailable' }]);
  } finally { await s.close(); await fake.close(); }
});
