// End to end: the real connector behind the real provider loopback. The upstream answers 401 to the bearer it was first given and 200 to
// the refreshed one, so the forwarder's 401 -> tokenFor({ refresh: true }) -> retry path must do the refresh itself.
// The tokenFor wiring below is the same expression server.mjs uses for the local provider forwarder.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createConnector } from './connector.mjs';
import { startProviderLoopback } from './provider-proxy.mjs';

function memDb() {
  const rows = [];
  return {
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

// The gateway: DCR, the authorization_code exchange and refresh (rotating). Refresh tokens must start with rt-.
function gateway() {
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
  return { calls, fetchImpl };
}

async function wired({ upstreamOk = () => false } = {}) {
  const gw = gateway();
  const connector = createConnector({
    db: memDb(), fetchImpl: gw.fetchImpl, log: () => {}, now: () => 1_000_000,
    services: { sa: 'https://sa.test', mw: 'https://mw.test', sdk: 'https://sdk.test' },
  });
  const { state } = await connector.start({ service: 'sa' });
  await connector.callback({ code: 'c', state }); // the stored bearer is at-1
  const seen = [];
  const upstream = async (url, init) => {
    const bearer = init.headers.get('authorization');
    seen.push(bearer);
    const ok = upstreamOk(bearer);
    return new Response(JSON.stringify(ok ? { ok: true } : { error: 'unauthorized' }), { status: ok ? 200 : 401, headers: { 'content-type': 'application/json' } });
  };
  const loopback = await startProviderLoopback({
    serveOrigin: 'https://serve.test',
    tokenFor: ({ refresh } = {}) => connector.token('sa', { forceRefresh: Boolean(refresh) }),
    fetchImpl: upstream, log: () => {},
  });
  return { connector, gw, seen, loopback };
}

const post = (loopback, path) => fetch(`${loopback.openaiBase}${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{"input":"x"}' });

test('upstream 401 on the stored bearer -> one forced refresh -> retry with the new bearer succeeds', async () => {
  const { gw, seen, loopback, connector } = await wired({ upstreamOk: bearer => bearer === 'Bearer at-2' });
  try {
    const res = await post(loopback, '/responses');
    assert.equal(res.status, 200);
    assert.deepEqual(await res.json(), { ok: true });
    assert.deepEqual(seen, ['Bearer at-1', 'Bearer at-2']);
    const refreshes = gw.calls.filter(c => c.body.grant_type === 'refresh_token');
    assert.equal(refreshes.length, 1);
    assert.equal(refreshes[0].body.refresh_token, 'rt-1');
    assert.equal(refreshes[0].body.resource, 'https://sa.test/mcp');
    assert.equal(await connector.token('sa'), 'at-2'); // the rotated grant is what is stored now
  } finally { await loopback.close(); }
});

test('a bearer that is accepted needs no refresh', async () => {
  const { gw, seen, loopback } = await wired({ upstreamOk: () => true });
  try {
    const res = await post(loopback, '/responses');
    assert.equal(res.status, 200);
    assert.deepEqual(seen, ['Bearer at-1']);
    assert.equal(gw.calls.filter(c => c.body.grant_type === 'refresh_token').length, 0);
  } finally { await loopback.close(); }
});

test('a refreshed bearer that is still refused answers 401 after exactly one refresh', async () => {
  const { gw, seen, loopback } = await wired({ upstreamOk: () => false });
  try {
    const res = await post(loopback, '/responses');
    assert.equal(res.status, 401);
    assert.deepEqual(seen, ['Bearer at-1', 'Bearer at-2']);
    assert.equal(gw.calls.filter(c => c.body.grant_type === 'refresh_token').length, 1);
  } finally { await loopback.close(); }
});
