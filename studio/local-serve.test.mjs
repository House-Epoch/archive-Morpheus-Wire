import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtemp, readdir, rm } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import express from 'express';
import { makeExploreImages } from './explore-images.mjs';
import { createBearerVerifier, memoryExploreStore, mountLocalServe, supabaseConnectionFor } from './local-serve.mjs';

const sha = v => createHash('sha256').update(v).digest('hex');
const TOKEN_A = 'tok_owner_a_0000000000';
const TOKEN_B = 'tok_owner_b_0000000000';
const TOKEN_REFRESH = 'tok_refresh_000000000';
const TOKEN_UNKNOWN = 'tok_unknown_00000000000';
const AUDIENCE = new Set(['https://sa.test/mcp']);
const INTERNAL = 'https://sa.test';
const SERVICE = 'svc_token_0123456789';
const reply = (status, body) => ({ status, ok: status >= 200 && status < 300, json: async () => body });

// Story Atom verify_token stand-in: one row per raw token.
function verifyFetch(table, calls = []) {
  return async (url, init) => {
    calls.push({ url, init });
    const { token } = JSON.parse(init.body);
    const row = table[token];
    return row ? reply(row.status ?? 200, row.body) : reply(200, { active: false });
  };
}
const live = (overrides = {}) => ({ active: true, token_kind: 'access', scopes: ['media:write', 'projects:read'], user_id: 'sa-user-1', ...overrides });
const tokenRows = { [TOKEN_A]: { body: live() }, [TOKEN_B]: { body: live({ user_id: 'sa-user-2' }) }, [TOKEN_REFRESH]: { body: live({ token_kind: 'refresh' }) } };
const connections = {
  [sha(TOKEN_A)]: { owner_user_id: 'owner-a', resource: 'https://sa.test/mcp', client_id: 'web' },
  [sha(TOKEN_B)]: { owner_user_id: 'owner-b', resource: 'https://sa.test/mcp', client_id: 'web' },
};
const connectionFor = async hash => connections[hash] ?? null;
const verifierWith = (overrides = {}) => createBearerVerifier({
  internalUrl: INTERNAL, serviceToken: SERVICE, audience: AUDIENCE, connectionFor,
  fetchImpl: verifyFetch(tokenRows), ...overrides,
});
const req = token => ({ headers: token ? { authorization: 'Bearer ' + token } : {} });
async function failureOf(promise) {
  try { await promise; } catch (error) { return error; }
  assert.fail('expected a rejection');
}

test('verifier: a missing or malformed bearer is 401 invalid_token without a network call', async () => {
  const calls = [];
  const verify = verifierWith({ fetchImpl: verifyFetch(tokenRows, calls) });
  for (const headers of [{}, { authorization: 'Basic abcdefghijklmnopqrstu' }, { authorization: 'Bearer short' }, { authorization: 'Bearer has space in token value' }]) {
    const error = await failureOf(verify({ headers }));
    assert.equal(error.status, 401);
    assert.equal(error.message, 'invalid_token');
  }
  assert.equal(calls.length, 0);
});

test('verifier: missing configuration is 503 local_serve_unavailable', async () => {
  const error = await failureOf(verifierWith({ internalUrl: '' })(req(TOKEN_A)));
  assert.equal(error.status, 503);
  assert.equal(error.message, 'local_serve_unavailable');
  const error2 = await failureOf(verifierWith({ connectionFor: null })(req(TOKEN_A)));
  assert.equal(error2.message, 'local_serve_unavailable');
});

test('verifier: an inactive token is 401 invalid_token', async () => {
  const error = await failureOf(verifierWith()(req(TOKEN_UNKNOWN)));
  assert.equal(error.status, 401);
  assert.equal(error.message, 'invalid_token');
});

test('verifier: a refresh token (or any non-access kind) is 401 invalid_token', async () => {
  const error = await failureOf(verifierWith()(req(TOKEN_REFRESH)));
  assert.equal(error.status, 401);
  assert.equal(error.message, 'invalid_token');
  const apiKey = createBearerVerifier({
    internalUrl: INTERNAL, serviceToken: SERVICE, audience: AUDIENCE, connectionFor,
    fetchImpl: verifyFetch({ [TOKEN_A]: { body: live({ token_kind: 'api_key' }) } }),
  });
  assert.equal((await failureOf(apiKey(req(TOKEN_A)))).message, 'invalid_token');
});

test('verifier: a token without media:write is 403 insufficient_scope', async () => {
  const verify = createBearerVerifier({
    internalUrl: INTERNAL, serviceToken: SERVICE, audience: AUDIENCE, connectionFor,
    fetchImpl: verifyFetch({ [TOKEN_A]: { body: live({ scopes: ['projects:read'] }) } }),
  });
  const error = await failureOf(verify(req(TOKEN_A)));
  assert.equal(error.status, 403);
  assert.equal(error.message, 'insufficient_scope');
});

test('verifier: a resource outside the audience is 403 invalid_audience', async () => {
  const verify = verifierWith({ audience: new Set(['https://other.test/mcp']) });
  const error = await failureOf(verify(req(TOKEN_A)));
  assert.equal(error.status, 403);
  assert.equal(error.message, 'invalid_audience');
});

test('verifier: an unknown or revoked connection is 401 invalid_token', async () => {
  const verify = verifierWith({ connectionFor: async () => null });
  const error = await failureOf(verify(req(TOKEN_A)));
  assert.equal(error.status, 401);
  assert.equal(error.message, 'invalid_token');
});

test('verifier: a Story Atom 5xx is 503 auth_unavailable', async () => {
  const verify = verifierWith({ fetchImpl: verifyFetch({ [TOKEN_A]: { status: 503, body: {} } }) });
  const error = await failureOf(verify(req(TOKEN_A)));
  assert.equal(error.status, 503);
  assert.equal(error.message, 'auth_unavailable');
});

test('verifier: a network error or a connectionFor failure is 503 auth_unavailable', async () => {
  const down = verifierWith({ fetchImpl: async () => { throw new Error('connect ECONNREFUSED ' + TOKEN_A); } });
  const error = await failureOf(down(req(TOKEN_A)));
  assert.equal(error.status, 503);
  assert.equal(error.message, 'auth_unavailable');
  const broken = verifierWith({ connectionFor: async () => { throw new Error('db down'); } });
  assert.equal((await failureOf(broken(req(TOKEN_A)))).message, 'auth_unavailable');
});

test('verifier: the happy path returns the connection owner as person and the SA user id', async () => {
  const auth = await verifierWith()(req(TOKEN_A));
  assert.equal(auth.person, 'owner-a');
  assert.equal(auth.user_id, 'sa-user-1');
  assert.equal(auth.resource, 'https://sa.test/mcp');
  assert.deepEqual(auth.scopes, ['media:write', 'projects:read']);
});

test('verifier: a positive result is cached for cacheMs and a second call makes no fetch', async () => {
  const calls = [];
  let clock = 1_000_000;
  const verify = verifierWith({ fetchImpl: verifyFetch(tokenRows, calls), now: () => clock, cacheMs: 60000 });
  await verify(req(TOKEN_A));
  await verify(req(TOKEN_A));
  assert.equal(calls.length, 1);
  clock += 60001;
  await verify(req(TOKEN_A));
  assert.equal(calls.length, 2);
});

test('verifier: the token never appears in a thrown message or its fields', async () => {
  const cases = [
    verifierWith({ fetchImpl: async () => { throw new Error('socket hang up for ' + TOKEN_A); } }),
    verifierWith({ fetchImpl: verifyFetch({ [TOKEN_A]: { body: live({ active: false }) } }) }),
    verifierWith({ fetchImpl: verifyFetch({ [TOKEN_A]: { status: 500, body: {} } }) }),
    verifierWith({ connectionFor: async () => { throw new Error('leak ' + TOKEN_A); } }),
    verifierWith({ audience: new Set() }),
  ];
  for (const verify of cases) {
    const error = await failureOf(verify(req(TOKEN_A)));
    const seen = JSON.stringify({ message: error.message, status: error.status, code: error.code, name: error.name });
    assert.equal(seen.includes(TOKEN_A), false);
    assert.equal(seen.includes(sha(TOKEN_A)), false);
  }
});

test('supabaseConnectionFor: expired, revoked, refresh and dead-connection rows are null', async () => {
  const future = new Date(Date.now() + 3600_000).toISOString();
  const past = new Date(Date.now() - 3600_000).toISOString();
  const liveConnection = { owner_user_id: 'owner-a', resource: 'https://sa.test/mcp', client_id: 'web', revoked_at: null };
  const cases = [
    { kind: 'access', expires_at: past, revoked_at: null, connection: liveConnection },
    { kind: 'access', expires_at: future, revoked_at: '2026-10-01T00:00:00Z', connection: liveConnection },
    { kind: 'refresh', expires_at: future, revoked_at: null, connection: liveConnection },
    { kind: 'access', expires_at: future, revoked_at: null, connection: { ...liveConnection, revoked_at: '2026-10-01T00:00:00Z' } },
    { kind: 'access', expires_at: future, revoked_at: null, connection: null },
    null,
  ];
  for (const row of cases) {
    const lookup = supabaseConnectionFor(fakeClient(row).client);
    assert.equal(await lookup('h'.repeat(64)), null);
  }
});

test('supabaseConnectionFor: a live access token returns the owner, resource and client', async () => {
  const future = new Date(Date.now() + 3600_000).toISOString();
  const fake = fakeClient({ kind: 'access', expires_at: future, revoked_at: null, connection: { owner_user_id: 42, resource: 'https://sa.test/mcp', client_id: 'web', revoked_at: null } });
  const found = await supabaseConnectionFor(fake.client)('abc');
  assert.deepEqual(found, { owner_user_id: '42', resource: 'https://sa.test/mcp', client_id: 'web' });
  assert.equal(fake.calls.table, 'mwcp_tokens');
  assert.equal(fake.calls.eq[0], 'hash');
  assert.equal(fake.calls.eq[1], 'abc');
  assert.match(fake.calls.cols, /mwcp_connections\(owner_user_id,resource,client_id,revoked_at\)/);
});

test('supabaseConnectionFor: a query error throws with status 503', async () => {
  const fake = fakeClient(null, { message: 'relation missing' });
  const error = await failureOf(supabaseConnectionFor(fake.client)('abc'));
  assert.equal(error.status, 503);
  assert.equal(error.message, 'auth_unavailable');
});

function fakeClient(row, error = null) {
  const calls = {};
  const client = {
    from(table) {
      calls.table = table;
      return {
        select(cols) {
          calls.cols = cols;
          return { eq(col, value) { calls.eq = [col, value]; return { maybeSingle: async () => ({ data: row, error }) }; } };
        },
      };
    },
  };
  return { client, calls };
}

// ---- routes: a real express app on an ephemeral port ----

async function startServe(overrides = {}) {
  const logs = [];
  const explored = [];
  const png = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, ...Array.from({ length: 64 }, (_, i) => i)]);
  const opts = {
    verify: verifierWith(),
    // Stand-in maker: saves its bytes into the store the route hands it, as makeExploreImages does.
    makeExplore: async args => {
      explored.push(args);
      await args.store.save({ id: 'ex_0123456789ab', png, outputTokens: 12, usd: 0.00036, label: 'Full figure', prompt: 'a face', project: args.project, person: args.person });
      return [{ id: 'ex_0123456789ab', label: 'Full figure', prompt: 'a face' }];
    },
    log: entry => logs.push(entry),
    ...overrides,
  };
  const app = express();
  mountLocalServe(app, opts);
  const server = await new Promise(resolve => { const s = app.listen(0, '127.0.0.1', () => resolve(s)); });
  const base = `http://127.0.0.1:${server.address().port}`;
  return {
    base, png, logs, explored,
    close: () => { server.closeAllConnections?.(); return new Promise(resolve => server.close(resolve)); },
  };
}
const post = (base, body, token = TOKEN_A) => fetch(base + '/studio-api/serve/explore-images', {
  method: 'POST',
  headers: { 'content-type': 'application/json', ...(token ? { authorization: 'Bearer ' + token } : {}) },
  body: typeof body === 'string' ? body : JSON.stringify(body),
});
const validBody = (extra = {}) => ({ project: 'proj-1', prompts: [{ label: 'Full figure', prompt: 'a face' }], ...extra });

test('route: happy path returns base64 PNG equal to the stored bytes and passes person, project and decoded references', async () => {
  const s = await startServe();
  try {
    const refBytes = Buffer.from('reference-picture-bytes');
    const response = await post(s.base, validBody({ prompts: [{ label: 'Full figure', prompt: 'a face', subject: 'Mara', iteration_of: 'ex_aaaaaaaaaaaa', references: [{ mime_type: 'image/png', data_base64: refBytes.toString('base64') }] }] }));
    assert.equal(response.status, 200);
    assert.equal(response.headers.get('cache-control'), 'no-store');
    const body = await response.json();
    assert.equal(body.images.length, 1);
    const [image] = body.images;
    assert.equal(image.id, 'ex_0123456789ab');
    assert.equal(image.label, 'Full figure');
    assert.equal(image.prompt, 'a face');
    assert.equal(image.mime_type, 'image/png');
    assert.deepEqual(Buffer.from(image.data_base64, 'base64'), s.png);
    assert.equal(s.explored.length, 1);
    assert.equal(s.explored[0].person, 'owner-a');
    assert.equal(s.explored[0].project, 'proj-1');
    assert.equal(s.explored[0].prompts[0].prompt, 'a face');
    assert.equal(s.explored[0].prompts[0].subject, 'Mara');
    assert.ok(Buffer.isBuffer(s.explored[0].prompts[0].references[0].bytes));
    assert.deepEqual(s.explored[0].prompts[0].references[0].bytes, refBytes);
    assert.equal(s.explored[0].prompts[0].references[0].mime_type, 'image/png');
    assert.equal(typeof s.explored[0].store.save, 'function');
    assert.equal(image.usd, 0.00036);
    assert.equal(s.logs.length, 1);
    assert.equal(s.logs[0].event, 'local_serve');
    assert.equal(s.logs[0].route, 'explore_images');
    assert.equal(s.logs[0].status, 200);
    assert.equal(s.logs[0].count, 1);
    assert.equal(s.logs[0].person_hash, sha('owner-a').slice(0, 16));
    const logged = JSON.stringify(s.logs);
    assert.equal(logged.includes(TOKEN_A), false);
    assert.equal(logged.includes('a face'), false);
    assert.equal(logged.includes('proj-1'), false);
  } finally { await s.close(); }
});

test('route: makeExplore gets a fresh store per request; the bytes and usd saved into it come back inline', async () => {
  const seen = [];
  const bytes = Buffer.from('png-bytes-for-the-store-test');
  const s = await startServe({
    makeExplore: async ({ store, person, project, prompts }) => {
      seen.push({ store, person, project, prompts });
      await store.save({ id: 'ex_aaaaaaaaaaaa', png: bytes, outputTokens: 7, usd: 0.00021, label: 'Portrait', prompt: 'p', project, person });
      return [{ id: 'ex_aaaaaaaaaaaa', label: 'Portrait', prompt: 'p' }];
    },
  });
  try {
    for (let i = 0; i < 2; i++) {
      const response = await post(s.base, validBody({ prompts: [{ label: 'Portrait', prompt: 'p' }] }));
      assert.equal(response.status, 200);
      const { images } = await response.json();
      assert.equal(images.length, 1);
      assert.deepEqual(Buffer.from(images[0].data_base64, 'base64'), bytes);
      assert.equal(images[0].usd, 0.00021);
      assert.equal(images[0].mime_type, 'image/png');
      assert.equal(images[0].url, undefined);
    }
    assert.equal(seen.length, 2);
    assert.notEqual(seen[0].store, seen[1].store);
    assert.equal(seen[0].person, 'owner-a');
    assert.equal(seen[0].project, 'proj-1');
    for (const fn of ['save', 'usedToday', 'read']) assert.equal(typeof seen[0].store[fn], 'function');
  } finally { await s.close(); }
});

test('route: the real image maker returns the PNG inline and writes nothing to disk or to any other store', async () => {
  const tmp = await mkdtemp(path.join(os.tmpdir(), 'local-serve-stateless-'));
  try {
    const png = Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), Buffer.from('stateless-png')]);
    const fetchCalls = [];
    const fetchImpl = async (url, init) => {
      fetchCalls.push({ url, init });
      return { ok: true, status: 200, json: async () => ({ data: [{ b64_json: png.toString('base64') }], usage: { output_tokens: 10 } }) };
    };
    // The cloud money store: the local route has no path to it, so it must never be called.
    let moneyCalls = 0;
    const money = {
      save: async () => { moneyCalls++; throw new Error('money store must not be used by local serve'); },
      usedToday: async () => { moneyCalls++; throw new Error('money store must not be used by local serve'); },
      read: async () => { moneyCalls++; throw new Error('money store must not be used by local serve'); },
    };
    const seenStores = [];
    const s = await startServe({
      makeExplore: args => {
        seenStores.push(args.store);
        return makeExploreImages({ ...args, key: 'k', replicateToken: null, fetchImpl, dir: tmp });
      },
    });
    try {
      const response = await post(s.base, validBody());
      assert.equal(response.status, 200);
      const { images } = await response.json();
      assert.equal(images.length, 1);
      assert.deepEqual(Buffer.from(images[0].data_base64, 'base64'), png);
      assert.equal(images[0].mime_type, 'image/png');
      assert.equal(images[0].label, 'Full figure');
      assert.ok(images[0].prompt.endsWith('a face'));
      assert.ok(Math.abs(images[0].usd - 0.0003) < 1e-12);
      assert.equal(images[0].url, undefined);
      assert.equal(fetchCalls.length, 1);
      assert.equal(fetchCalls[0].url, 'https://api.openai.com/v1/images/generations');
      assert.equal(seenStores.length, 1);
      assert.notEqual(seenStores[0], money);
      assert.equal(moneyCalls, 0);
      assert.deepEqual(await readdir(tmp), []);
      const logged = JSON.stringify(s.logs);
      assert.equal(logged.includes('proj-1'), false);
      assert.equal(logged.includes('a face'), false);
    } finally { await s.close(); }
  } finally { await rm(tmp, { recursive: true, force: true }); }
});

test('route: an image the maker did not save is 502 explore_failed', async () => {
  const s = await startServe({ makeExplore: async () => [{ id: 'ex_bbbbbbbbbbbb', label: 'A', prompt: 'p' }] });
  try {
    const response = await post(s.base, validBody());
    assert.equal(response.status, 502);
    assert.deepEqual(await response.json(), { error: 'explore_failed' });
  } finally { await s.close(); }
});

test('route: the GET explore route is gone and answers 404', async () => {
  const s = await startServe();
  try {
    const response = await fetch(`${s.base}/studio-api/serve/explore/ex_000000000000`, { headers: { authorization: 'Bearer ' + TOKEN_A } });
    assert.equal(response.status, 404);
  } finally { await s.close(); }
});

test('memoryExploreStore: take hands a saved image out once and nothing else is kept', async () => {
  const { store, take } = memoryExploreStore();
  await store.save({ id: 'ex_111111111111', png: Buffer.from('a'), usd: 0.5 });
  assert.deepEqual(take('ex_111111111111'), { png: Buffer.from('a'), usd: 0.5 });
  assert.equal(take('ex_111111111111'), null);
  await store.save({ id: 'ex_222222222222', png: Buffer.from('b'), outputTokens: 3 });
  assert.equal(take('ex_222222222222').usd, null);
  assert.equal(await store.usedToday('owner-a'), 0);
  assert.equal(await store.read({ person: 'owner-a', id: 'ex_222222222222' }), null);
  assert.equal(take('never_saved'), null);
});

test('route: missing bearer is 401 and nothing is made', async () => {
  const s = await startServe();
  try {
    const response = await post(s.base, validBody(), null);
    assert.equal(response.status, 401);
    assert.equal((await response.json()).error, 'invalid_token');
    assert.equal(s.explored.length, 0);
  } finally { await s.close(); }
});

test('route: a bad body is 400 invalid_request', async () => {
  const s = await startServe();
  try {
    const bad = [
      validBody({ project: '' }),
      validBody({ project: 'x'.repeat(201) }),
      validBody({ prompts: [] }),
      validBody({ prompts: Array.from({ length: 7 }, () => ({ prompt: 'p' })) }),
      validBody({ prompts: [{ prompt: '' }] }),
      validBody({ prompts: [{ prompt: 'p', first_base: 'yes' }] }),
      validBody({ prompts: [{ prompt: 'p', references: [{ mime_type: 'image/gif', data_base64: 'AAAA' }] }] }),
      validBody({ prompts: [{ prompt: 'p', references: Array.from({ length: 5 }, () => ({ mime_type: 'image/png', data_base64: 'AAAA' })) }] }),
      validBody({ prompts: [{ prompt: 'p', references: [{ mime_type: 'image/png', data_base64: 'not base64!' }] }] }),
      '{not json',
    ];
    for (const body of bad) {
      const response = await post(s.base, body);
      assert.equal(response.status, 400, JSON.stringify(body).slice(0, 80));
      assert.equal((await response.json()).error, 'invalid_request');
    }
    assert.equal(s.explored.length, 0);
  } finally { await s.close(); }
});

test('route: explore_unavailable is 503, explore_failed is 502, anything else is 500 with no upstream text', async () => {
  const cases = [
    [Object.assign(new Error('no key'), { code: 'explore_unavailable' }), 503, 'explore_unavailable'],
    [Object.assign(new Error('upstream'), { code: 'explore_failed' }), 502, 'explore_failed'],
    [new Error('bearer sk-live-secret-123 leaked'), 500, 'server_error'],
  ];
  for (const [error, status, code] of cases) {
    const s = await startServe({ makeExplore: async () => { throw error; } });
    try {
      const response = await post(s.base, validBody());
      assert.equal(response.status, status);
      const text = await response.text();
      assert.deepEqual(JSON.parse(text), { error: code });
      assert.equal(text.includes('sk-live'), false);
    } finally { await s.close(); }
  }
});

test('route: a 3 MB reference payload is accepted by the 20 mb parser', async () => {
  const s = await startServe();
  try {
    const big = Buffer.alloc(3 * 1024 * 1024, 7);
    const body = validBody({ prompts: [{ prompt: 'a face', references: [{ mime_type: 'image/png', data_base64: big.toString('base64') }] }] });
    const payload = JSON.stringify(body);
    assert.ok(payload.length > 2 * 1024 * 1024);
    const response = await post(s.base, payload);
    assert.equal(response.status, 200);
    assert.equal(s.explored[0].prompts[0].references[0].bytes.length, big.length);
  } finally { await s.close(); }
});
