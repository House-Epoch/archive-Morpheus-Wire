import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createConnector, registerConnectorRoutes } from './connector.mjs';

function memDb() {
  const rows = [];
  return {
    rows,
    async select(table, where = {}, { limit } = {}) {
      const out = rows.filter(r => r.t === table && Object.entries(where).every(([k, v]) => r.row[k] === v)).map(r => structuredClone(r.row));
      return limit ? out.slice(0, limit) : out;
    },
    async upsert(table, row, on) {
      const at = rows.findIndex(r => r.t === table && on.every(c => r.row[c] === row[c]));
      if (at >= 0) rows[at].row = { ...rows[at].row, ...structuredClone(row) }; else rows.push({ t: table, row: structuredClone(row) });
    },
    async remove(table, where) {
      for (let i = rows.length - 1; i >= 0; i--) if (rows[i].t === table && Object.entries(where).every(([k, v]) => rows[i].row[k] === v)) rows.splice(i, 1);
    },
  };
}

function setup({ t = { v: 1_000_000 }, db = memDb() } = {}) {
  const calls = [];
  let n = 0;
  const fetchImpl = async (url, init) => {
    const body = init.headers['Content-Type'] === 'application/json' ? JSON.parse(init.body) : Object.fromEntries(new URLSearchParams(init.body));
    calls.push({ url, body });
    const json = (status, data) => ({ ok: status < 400, status, json: async () => data });
    if (url.endsWith('/oauth/register')) return json(201, { client_id: 'client-1' });
    if (body.grant_type === 'authorization_code') return json(200, { access_token: 'at-' + ++n, refresh_token: 'rt-' + n, expires_in: 900, scope: 'projects:read' });
    if (body.grant_type === 'refresh_token') return body.refresh_token.startsWith('rt-') ? json(200, { access_token: 'at-' + ++n, refresh_token: 'rt-' + n, expires_in: 900 }) : json(400, { error: 'invalid_grant' });
    return json(400, {});
  };
  const connector = createConnector({ db, fetchImpl, log: () => {}, now: () => t.v, services: { sa: 'https://sa.test', mw: 'https://mw.test', sdk: 'https://sdk.test' } });
  return { connector, calls, t, db };
}

const refreshCalls = calls => calls.filter(c => c.body.grant_type === 'refresh_token');

test('not connected throws 401 connector_not_connected', async () => {
  const { connector } = setup();
  await assert.rejects(connector.token('sa'), e => e.status === 401 && e.message === 'connector_not_connected');
  const s = await connector.status();
  assert.equal(s.connected, false);
  assert.equal(s.redirect_uri, 'http://127.0.0.1:3106/oauth/callback');
});

test('DCR happens once and the authorize URL carries the PKCE and resource params', async () => {
  const { connector, calls } = setup();
  const a = await connector.start();
  await connector.start({ service: 'mw' });
  assert.equal(calls.filter(c => c.url.endsWith('/oauth/register')).length, 1);
  assert.deepEqual(calls[0].body.redirect_uris, ['http://127.0.0.1:3106/oauth/callback']);
  assert.equal(calls[0].body.token_endpoint_auth_method, 'none');
  const q = new URL(a.authorize_url).searchParams;
  assert.equal(q.get('response_type'), 'code');
  assert.equal(q.get('client_id'), 'client-1');
  assert.equal(q.get('redirect_uri'), 'http://127.0.0.1:3106/oauth/callback');
  assert.equal(q.get('code_challenge_method'), 'S256');
  assert.match(q.get('code_challenge'), /^[A-Za-z0-9_-]{43}$/);
  assert.equal(q.get('state'), a.state);
  assert.equal(q.get('resource'), 'https://sa.test/mcp');
});

test('callback exchanges the code with the verifier and stores the token; sdk reuses sa', async () => {
  const { connector, calls } = setup();
  const { authorize_url, state } = await connector.start({ service: 'sa' });
  const challenge = new URL(authorize_url).searchParams.get('code_challenge');
  assert.deepEqual(await connector.callback({ code: 'c1', state }), { ok: true, service: 'sa' });
  const ex = calls.at(-1).body;
  assert.equal(ex.grant_type, 'authorization_code');
  assert.equal(ex.resource, 'https://sa.test/mcp');
  const { createHash } = await import('node:crypto');
  assert.equal(createHash('sha256').update(ex.code_verifier).digest('base64url'), challenge);
  assert.equal(await connector.token('sa'), 'at-1');
  assert.equal(await connector.token('sdk'), 'at-1');
  await assert.rejects(connector.token('mw'), e => e.status === 401);
  await assert.rejects(connector.callback({ code: 'c1', state }), e => e.message === 'invalid_state');
  assert.equal((await connector.start()).service, 'mw');
});

test('refresh when under 120 s remain, rotating the refresh token', async () => {
  const { connector, calls, t } = setup();
  const { state } = await connector.start({ service: 'mw' });
  await connector.callback({ code: 'c', state });
  t.v += 700_000;
  assert.equal(await connector.token('mw'), 'at-1');
  t.v += 100_000; // 800 s of 900 s elapsed, 100 s left
  assert.equal(await connector.token('mw'), 'at-2');
  const r = calls.at(-1).body;
  assert.equal(r.grant_type, 'refresh_token');
  assert.equal(r.refresh_token, 'rt-1');
  assert.equal(r.resource, 'https://mw.test/mcp');
  t.v += 800_000;
  await connector.token('mw');
  assert.equal(calls.at(-1).body.refresh_token, 'rt-2');
});

test('routes: status, start opens the browser, callback chains sa -> mw in one click and ends on Connected page', async () => {
  const { connector } = setup();
  const handlers = {};
  const app = { get: (p, h) => (handlers['GET ' + p] = h), post: (p, h) => (handlers['POST ' + p] = h) };
  const opened = [];
  registerConnectorRoutes(app, connector, { openBrowser: u => opened.push(u) });
  const res = () => {
    const r = {
      code: 200,
      redirectUrl: null,
      status(c) { r.code = c; return r; },
      json(b) { r.body = b; return r; },
      type() { return r; },
      send(b) { r.body = b; return r; },
      redirect(c, u) { r.code = c; r.redirectUrl = u; return r; },
    };
    return r;
  };
  const s = res(); await handlers['GET /studio-api/connector/status']({}, s);
  assert.equal(s.body.connected, false);
  const st = res(); await handlers['POST /studio-api/connector/start']({ body: {} }, st);
  assert.equal(opened.length, 1); assert.equal(opened[0], st.body.authorize_url);
  const state1 = new URL(st.body.authorize_url).searchParams.get('state');
  const cb1 = res(); await handlers['GET /oauth/callback']({ query: { code: 'x1', state: state1 } }, cb1);
  assert.equal(cb1.code, 302);
  assert.ok(cb1.redirectUrl, 'first callback redirects to second service consent');
  assert.equal(new URL(cb1.redirectUrl).searchParams.get('resource'), 'https://mw.test/mcp');
  const state2 = new URL(cb1.redirectUrl).searchParams.get('state');
  const cb2 = res(); await handlers['GET /oauth/callback']({ query: { code: 'x2', state: state2 } }, cb2);
  assert.equal(cb2.code, 200);
  assert.match(cb2.body, /Connected\. You can close this tab\./);
  const s2 = res(); await handlers['GET /studio-api/connector/status']({}, s2);
  assert.equal(s2.body.connected, true);
  const bad = res(); await handlers['GET /oauth/callback']({ query: { error: 'access_denied' } }, bad);
  assert.equal(bad.code, 400);
});

test('forced refresh refreshes a token that is still valid, with no consent, and rotates the refresh token', async () => {
  const { connector, calls } = setup();
  const { state } = await connector.start({ service: 'mw' });
  await connector.callback({ code: 'c', state });
  assert.equal(await connector.token('mw', { forceRefresh: true }), 'at-2');
  assert.equal(refreshCalls(calls).length, 1);
  assert.equal(refreshCalls(calls)[0].body.refresh_token, 'rt-1');
  assert.equal(refreshCalls(calls)[0].body.resource, 'https://mw.test/mcp');
  assert.equal(calls.filter(c => c.url.endsWith('/oauth/register')).length, 1);
  assert.equal(await connector.token('mw', { forceRefresh: true }), 'at-3');
  assert.equal(refreshCalls(calls)[1].body.refresh_token, 'rt-2');
});

test('forced refresh with a rejected bearer that is no longer stored returns the stored token and makes no gateway call', async () => {
  const { connector, calls } = setup();
  const { state } = await connector.start({ service: 'mw' });
  await connector.callback({ code: 'c', state });
  const before = calls.length;
  assert.equal(await connector.token('mw', { forceRefresh: true, rejected: 'at-stale' }), 'at-1');
  assert.equal(calls.length, before);
  assert.equal(await connector.token('mw', { forceRefresh: true, rejected: 'at-1' }), 'at-2');
  assert.equal(refreshCalls(calls).length, 1);
});

test('two concurrent forced calls share one gateway refresh', async () => {
  const { connector, calls } = setup();
  const { state } = await connector.start({ service: 'mw' });
  await connector.callback({ code: 'c', state });
  const [a, b] = await Promise.all([
    connector.token('mw', { forceRefresh: true, rejected: 'at-1' }),
    connector.token('mw', { forceRefresh: true, rejected: 'at-1' }),
  ]);
  assert.equal(a, 'at-2');
  assert.equal(b, 'at-2');
  assert.equal(refreshCalls(calls).length, 1);
});

test('a forced call that read a rotated-away copy uses the stored token and does not send the spent refresh token', async () => {
  const base = memDb();
  let staleRow = null;
  const db = {
    select: async (table, where, opts) => {
      if (staleRow && table === 'connector_state' && where.key === 'token:mw') { const row = staleRow; staleRow = null; return [row]; }
      return base.select(table, where, opts);
    },
    upsert: (...args) => base.upsert(...args),
    remove: (...args) => base.remove(...args),
  };
  const { connector, calls } = setup({ db });
  const { state } = await connector.start({ service: 'mw' });
  await connector.callback({ code: 'c', state });
  const snapshot = (await base.select('connector_state', { key: 'token:mw' }))[0]; // at-1 / rt-1, taken before the rotation
  assert.equal(await connector.token('mw', { forceRefresh: true }), 'at-2'); // rotates to rt-2 and stores it
  staleRow = snapshot; // the next read returns the pre-rotation copy, as a caller that read before the rotation would see it
  assert.equal(await connector.token('mw', { forceRefresh: true, rejected: 'at-1' }), 'at-2');
  assert.equal(refreshCalls(calls).length, 1); // rt-1 was not sent again
  assert.equal(await connector.token('mw', { forceRefresh: true, rejected: 'at-2' }), 'at-3');
  assert.equal(refreshCalls(calls)[1].body.refresh_token, 'rt-2');
});

test('a forced refresh the gateway refuses with 400 deletes the token and throws connector_not_connected', async () => {
  const { connector, db } = setup();
  const { state } = await connector.start({ service: 'mw' });
  await connector.callback({ code: 'c', state });
  await db.upsert('connector_state', { key: 'token:mw', value: JSON.stringify({ access_token: 'at-1', refresh_token: 'revoked', expires_at: 0, resource: 'https://mw.test/mcp', scope: null }) }, ['key']);
  await assert.rejects(connector.token('mw', { forceRefresh: true }), e => e.status === 401 && e.message === 'connector_not_connected');
  assert.deepEqual(await db.select('connector_state', { key: 'token:mw' }), []);
  assert.equal((await connector.status()).resources.mw.connected, false);
});
