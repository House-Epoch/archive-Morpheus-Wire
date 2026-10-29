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

function setup({ t = { v: 1_000_000 } } = {}) {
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
  const connector = createConnector({ db: memDb(), fetchImpl, log: () => {}, now: () => t.v, services: { sa: 'https://sa.test', mw: 'https://mw.test', sdk: 'https://sdk.test' } });
  return { connector, calls, t };
}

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

test('routes: status, start opens the browser, callback page', async () => {
  const { connector } = setup();
  const handlers = {};
  const app = { get: (p, h) => (handlers['GET ' + p] = h), post: (p, h) => (handlers['POST ' + p] = h) };
  const opened = [];
  registerConnectorRoutes(app, connector, { openBrowser: u => opened.push(u) });
  const res = () => { const r = { code: 200, status(c) { r.code = c; return r; }, json(b) { r.body = b; return r; }, type() { return r; }, send(b) { r.body = b; return r; } }; return r; };
  const s = res(); await handlers['GET /studio-api/connector/status']({}, s);
  assert.equal(s.body.connected, false);
  const st = res(); await handlers['POST /studio-api/connector/start']({ body: {} }, st);
  assert.equal(opened.length, 1); assert.equal(opened[0], st.body.authorize_url);
  const state = new URL(st.body.authorize_url).searchParams.get('state');
  const cb = res(); await handlers['GET /oauth/callback']({ query: { code: 'x', state } }, cb);
  assert.match(cb.body, /Connected\. You can close this tab\./);
  const bad = res(); await handlers['GET /oauth/callback']({ query: { error: 'access_denied' } }, bad);
  assert.equal(bad.code, 400);
});
