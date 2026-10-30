import './test-fast-image-gate.mjs';   // before any module that loads the image gate
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import express from 'express';
import { createBearerVerifier, mountLocalServe, supabaseConnectionFor } from './local-serve.mjs';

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

// ---- proxy: a real express app on an ephemeral port, with the same JSON skip as studio/server.mjs ----

const OPENAI_KEY = 'sk-cloud-openai-test-key';
const REPLICATE_KEY = 'r8_cloud_replicate_test';
const HIGGS_KEY = 'hfid_cloud:hfsecret_test';
const KEYS = { openai: OPENAI_KEY, replicate: REPLICATE_KEY, higgsfield: HIGGS_KEY };
const UUID = '3f2b9c1e-5a4d-4e8f-9b7a-1c2d3e4f5a6b';
const enc = text => new TextEncoder().encode(text);

// Upstream stand-in: records every call and answers with a real Response built by respond({ url, init }).
function upstreamStub(respond = () => ({ body: '{"ok":true}', type: 'application/json' })) {
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url, init });
    const r = respond({ url, init });
    return new Response(r.body ?? null, { status: r.status ?? 200, headers: r.type ? { 'content-type': r.type } : {} });
  };
  return { calls, fetchImpl };
}

async function startProxy({ verify = verifierWith(), upstream = upstreamStub(), env = {}, keys = KEYS, now = Date.now } = {}) {
  const logs = [];
  const app = express();
  app.use(express.json({ limit: '2mb', type: req => !req.path.startsWith('/studio-api/serve/') && req.is('application/json') }));
  mountLocalServe(app, { verify, keys, fetchImpl: upstream.fetchImpl, log: entry => logs.push(entry), env, now });
  const server = await new Promise(resolve => { const s = app.listen(0, '127.0.0.1', () => resolve(s)); });
  return {
    base: `http://127.0.0.1:${server.address().port}`, logs, upstream,
    close: () => { server.closeAllConnections?.(); return new Promise(resolve => server.close(resolve)); },
  };
}
const call = (s, method, path, { token = TOKEN_A, headers = {}, body } = {}) => fetch(s.base + path, {
  method,
  headers: { ...(token ? { authorization: 'Bearer ' + token } : {}), ...headers },
  body,
});
const jsonCall = (s, path, value, extra = {}) => call(s, 'POST', path, { headers: { 'content-type': 'application/json' }, body: JSON.stringify(value), ...extra });
const within = (promise, ms, label) => Promise.race([promise, new Promise((_, reject) => setTimeout(() => reject(new Error('timed out: ' + label)), ms).unref())]);

// A multipart/form-data body: pairs of [name, value] text fields, then one image file part.
function multipart(pairs, boundary = 'BOUNDARY0123') {
  let body = '';
  for (const [name, value] of pairs) body += `--${boundary}\r\nContent-Disposition: form-data; name="${name}"\r\n\r\n${value}\r\n`;
  body += `--${boundary}\r\nContent-Disposition: form-data; name="image"; filename="a.png"\r\nContent-Type: image/png\r\n\r\nPNGDATA\r\n--${boundary}--\r\n`;
  return { body, type: `multipart/form-data; boundary=${boundary}` };
}

test('proxy: an allowed OpenAI JSON call goes out with the cloud key; the client bearer and cookies are dropped; the body is unchanged', async () => {
  const upstream = upstreamStub(() => ({ body: '{"id":"resp_1"}', type: 'application/json' }));
  const s = await startProxy({ upstream });
  try {
    const payload = JSON.stringify({ model: 'gpt-6-luna', input: 'hello' });
    const res = await call(s, 'POST', '/studio-api/serve/openai/v1/responses', {
      headers: { 'content-type': 'application/json', cookie: 'sid=abc', 'x-custom': '1' }, body: payload,
    });
    assert.equal(res.status, 200);
    assert.equal(res.headers.get('cache-control'), 'no-store');
    assert.equal(await res.text(), '{"id":"resp_1"}');
    assert.equal(upstream.calls.length, 1);
    const { url, init } = upstream.calls[0];
    assert.equal(url, 'https://api.openai.com/v1/responses');
    assert.equal(init.method, 'POST');
    assert.equal(init.headers.authorization, 'Bearer ' + OPENAI_KEY);
    assert.equal(init.headers.cookie, undefined);
    assert.equal(init.headers['x-custom'], undefined);
    assert.equal(init.headers['content-type'], 'application/json');
    assert.equal(Buffer.from(init.body).toString('utf8'), payload);
    assert.equal(JSON.stringify(init.headers).includes(TOKEN_A), false);
  } finally { await s.close(); }
});

test('proxy: the upstream status and body come back unchanged, including a 429 from the provider', async () => {
  const upstream = upstreamStub(() => ({ status: 429, body: '{"error":{"type":"rate_limit"}}', type: 'application/json' }));
  const s = await startProxy({ upstream });
  try {
    const res = await jsonCall(s, '/studio-api/serve/openai/v1/chat/completions', { model: 'gpt-6-luna', messages: [] });
    assert.equal(res.status, 429);
    assert.equal(res.headers.get('content-type'), 'application/json');
    assert.deepEqual(await res.json(), { error: { type: 'rate_limit' } });
  } finally { await s.close(); }
});

test('proxy: a JSON model outside the allow-list, or no model at all, is 403 not_allowed and nothing goes upstream', async () => {
  const upstream = upstreamStub();
  const s = await startProxy({ upstream });
  try {
    for (const value of [{ model: 'gpt-4o', input: 'x' }, { input: 'no model here' }, { model: 42 }]) {
      const res = await jsonCall(s, '/studio-api/serve/openai/v1/responses', value);
      assert.equal(res.status, 403);
      assert.deepEqual(await res.json(), { error: 'not_allowed' });
    }
    assert.equal(upstream.calls.length, 0);
  } finally { await s.close(); }
});

test('proxy: a path, method or provider outside the allow-list is 403 not_allowed, and the old explore route is gone', async () => {
  const upstream = upstreamStub();
  const s = await startProxy({ upstream });
  try {
    const refused = [
      () => jsonCall(s, '/studio-api/serve/openai/v1/files', { model: 'gpt-6-luna' }),
      () => call(s, 'GET', '/studio-api/serve/openai/v1/responses'),
      () => call(s, 'DELETE', '/studio-api/serve/openai/v1/responses'),
      () => jsonCall(s, '/studio-api/serve/openai/v1%2Fresponses', { model: 'gpt-6-luna' }),
      () => jsonCall(s, '/studio-api/serve/openai/v1/responses/extra', { model: 'gpt-6-luna' }),
      () => call(s, 'GET', '/studio-api/serve/replicate/v1/models'),
      () => call(s, 'GET', '/studio-api/serve/higgsfield/requests/not-a-uuid/status'),
      () => call(s, 'GET', '/studio-api/serve/anthropic/v1/messages'),
      () => call(s, 'GET', '/studio-api/serve/openai'),
      () => jsonCall(s, '/studio-api/serve/explore-images', { project: 'p', prompts: [] }),
    ];
    for (const attempt of refused) {
      const res = await attempt();
      assert.equal(res.status, 403);
      assert.deepEqual(await res.json(), { error: 'not_allowed' });
    }
    assert.equal(upstream.calls.length, 0);
  } finally { await s.close(); }
});

test('proxy: the replicate status GET is allowed with the cloud token; predictions for other models are refused', async () => {
  const upstream = upstreamStub(() => ({ body: '{"status":"succeeded"}', type: 'application/json' }));
  const s = await startProxy({ upstream });
  try {
    const ok = await call(s, 'GET', '/studio-api/serve/replicate/v1/predictions/abc123xyz');
    assert.equal(ok.status, 200);
    assert.deepEqual(await ok.json(), { status: 'succeeded' });
    const { url, init } = upstream.calls[0];
    assert.equal(url, 'https://api.replicate.com/v1/predictions/abc123xyz');
    assert.equal(init.method, 'GET');
    assert.equal(init.headers.authorization, 'Bearer ' + REPLICATE_KEY);
    assert.equal(init.body, undefined);
    const other = await jsonCall(s, '/studio-api/serve/replicate/v1/models/someone/else/predictions', { input: {} });
    assert.equal(other.status, 403);
    assert.deepEqual(await other.json(), { error: 'not_allowed' });
    assert.equal(upstream.calls.length, 1);
  } finally { await s.close(); }
});

test('proxy: the replicate p-image prediction POST is allowed with the cloud token; the body is forwarded unchanged', async () => {
  const upstream = upstreamStub(() => ({ status: 201, body: '{"id":"pred1"}', type: 'application/json' }));
  const s = await startProxy({ upstream });
  try {
    const payload = JSON.stringify({ input: { prompt: 'a lighthouse' } });
    const res = await jsonCall(s, '/studio-api/serve/replicate/v1/models/prunaai/p-image/predictions', { input: { prompt: 'a lighthouse' } });
    assert.equal(res.status, 201);
    assert.deepEqual(await res.json(), { id: 'pred1' });
    const { url, init } = upstream.calls[0];
    assert.equal(url, 'https://api.replicate.com/v1/models/prunaai/p-image/predictions');
    assert.equal(init.headers.authorization, 'Bearer ' + REPLICATE_KEY);
    assert.equal(Buffer.from(init.body).toString('utf8'), payload);
  } finally { await s.close(); }
});

test('proxy: higgsfield flare POST and request status GET use the Key header with the cloud key', async () => {
  const upstream = upstreamStub(() => ({ body: '{"request_id":"' + UUID + '"}', type: 'application/json' }));
  const s = await startProxy({ upstream });
  try {
    const post = await jsonCall(s, '/studio-api/serve/higgsfield/marketing-studio/image/flare', { prompt: 'x' });
    assert.equal(post.status, 200);
    assert.equal(upstream.calls[0].url, 'https://api.higgsfield.ai/marketing-studio/image/flare');
    assert.equal(upstream.calls[0].init.headers.authorization, 'Key ' + HIGGS_KEY);
    const status = await call(s, 'GET', '/studio-api/serve/higgsfield/requests/' + UUID + '/status');
    assert.equal(status.status, 200);
    assert.equal(upstream.calls[1].url, 'https://api.higgsfield.ai/requests/' + UUID + '/status');
    assert.equal(upstream.calls[1].init.method, 'GET');
    assert.equal(upstream.calls[1].init.headers.authorization, 'Key ' + HIGGS_KEY);
    const other = await call(s, 'GET', '/studio-api/serve/higgsfield/requests/not-a-uuid/status');
    assert.equal(other.status, 403);
  } finally { await s.close(); }
});

test('proxy: multipart images/edits and transcriptions enforce the model field; a second model field is refused', async () => {
  const upstream = upstreamStub();
  const s = await startProxy({ upstream });
  try {
    const good = multipart([['model', 'gpt-image-2'], ['prompt', 'sketch']]);
    const ok = await call(s, 'POST', '/studio-api/serve/openai/v1/images/edits', { headers: { 'content-type': good.type }, body: good.body });
    assert.equal(ok.status, 200);
    assert.equal(upstream.calls.length, 1);
    assert.equal(Buffer.from(upstream.calls[0].init.body).toString('latin1'), good.body);
    assert.equal(upstream.calls[0].init.headers['content-type'], good.type);

    const badModel = multipart([['model', 'dall-e-3']]);
    const refusedModel = await call(s, 'POST', '/studio-api/serve/openai/v1/images/edits', { headers: { 'content-type': badModel.type }, body: badModel.body });
    assert.equal(refusedModel.status, 403);
    assert.deepEqual(await refusedModel.json(), { error: 'not_allowed' });

    const noModel = multipart([['prompt', 'no model']]);
    assert.equal((await call(s, 'POST', '/studio-api/serve/openai/v1/images/edits', { headers: { 'content-type': noModel.type }, body: noModel.body })).status, 403);

    const twoModels = multipart([['model', 'whisper-1'], ['model', 'gpt-image-2']]);
    assert.equal((await call(s, 'POST', '/studio-api/serve/openai/v1/images/edits', { headers: { 'content-type': twoModels.type }, body: twoModels.body })).status, 403);

    const transcribe = multipart([['model', 'whisper-1']]);
    assert.equal((await call(s, 'POST', '/studio-api/serve/openai/v1/audio/transcriptions', { headers: { 'content-type': transcribe.type }, body: transcribe.body })).status, 200);
    const notWhisper = multipart([['model', 'gpt-image-2']]);
    assert.equal((await call(s, 'POST', '/studio-api/serve/openai/v1/audio/transcriptions', { headers: { 'content-type': notWhisper.type }, body: notWhisper.body })).status, 403);

    const notMultipart = await call(s, 'POST', '/studio-api/serve/openai/v1/images/edits', { headers: { 'content-type': 'application/json' }, body: '{"model":"gpt-image-2"}' });
    assert.equal(notMultipart.status, 400);
    assert.equal(upstream.calls.length, 2);
  } finally { await s.close(); }
});

test('proxy: LOCAL_SERVE_OPENAI_MODELS replaces the chat and image set; transcription stays whisper-1', async () => {
  const upstream = upstreamStub();
  const s = await startProxy({ upstream, env: { LOCAL_SERVE_OPENAI_MODELS: 'gpt-5.5' } });
  try {
    assert.equal((await jsonCall(s, '/studio-api/serve/openai/v1/responses', { model: 'gpt-5.5' })).status, 200);
    assert.equal((await jsonCall(s, '/studio-api/serve/openai/v1/responses', { model: 'gpt-6-luna' })).status, 403);
    const whisperWithOverride = multipart([['model', 'gpt-5.5']]);
    assert.equal((await call(s, 'POST', '/studio-api/serve/openai/v1/audio/transcriptions', { headers: { 'content-type': whisperWithOverride.type }, body: whisperWithOverride.body })).status, 403);
    assert.equal(upstream.calls.length, 1);
  } finally { await s.close(); }
});

test('proxy: a body over LOCAL_SERVE_MAX_BYTES is 413 payload_too_large and nothing goes upstream', async () => {
  const upstream = upstreamStub();
  const s = await startProxy({ upstream, env: { LOCAL_SERVE_MAX_BYTES: '1024' } });
  try {
    const big = JSON.stringify({ model: 'gpt-6-luna', input: 'x'.repeat(2000) });
    const res = await call(s, 'POST', '/studio-api/serve/openai/v1/responses', { headers: { 'content-type': 'application/json' }, body: big });
    assert.equal(res.status, 413);
    assert.deepEqual(await res.json(), { error: 'payload_too_large' });
    assert.equal(upstream.calls.length, 0);
  } finally { await s.close(); }
});

test('proxy: the default cap is 25 MB; a 3 MB body passes', async () => {
  const upstream = upstreamStub();
  const s = await startProxy({ upstream });
  try {
    const res = await jsonCall(s, '/studio-api/serve/openai/v1/responses', { model: 'gpt-6-luna', input: 'y'.repeat(3 * 1024 * 1024) });
    assert.equal(res.status, 200);
    assert.equal(upstream.calls.length, 1);
  } finally { await s.close(); }
});

test('proxy: more than LOCAL_SERVE_RATE_PER_MIN calls from one token is 429 with Retry-After; another token is not affected', async () => {
  let clock = 5_000_000;
  const upstream = upstreamStub();
  const s = await startProxy({ upstream, env: { LOCAL_SERVE_RATE_PER_MIN: '2' }, now: () => clock });
  try {
    assert.equal((await call(s, 'GET', '/studio-api/serve/replicate/v1/predictions/abc123')).status, 200);
    clock += 10_000;
    assert.equal((await call(s, 'GET', '/studio-api/serve/replicate/v1/predictions/abc123')).status, 200);
    clock += 10_000;
    const limited = await call(s, 'GET', '/studio-api/serve/replicate/v1/predictions/abc123');
    assert.equal(limited.status, 429);
    assert.deepEqual(await limited.json(), { error: 'rate_limited' });
    assert.equal(limited.headers.get('retry-after'), '40');
    assert.equal((await call(s, 'GET', '/studio-api/serve/replicate/v1/predictions/abc123', { token: TOKEN_B })).status, 200);
    clock += 41_000;
    assert.equal((await call(s, 'GET', '/studio-api/serve/replicate/v1/predictions/abc123')).status, 200);
    assert.equal(upstream.calls.length, 4);
  } finally { await s.close(); }
});

test('proxy: a provider with no cloud key is 503 provider_unavailable and nothing goes upstream', async () => {
  const upstream = upstreamStub();
  const s = await startProxy({ upstream, keys: { openai: '', replicate: '   ' } });
  try {
    const openai = await jsonCall(s, '/studio-api/serve/openai/v1/responses', { model: 'gpt-6-luna' });
    assert.equal(openai.status, 503);
    assert.deepEqual(await openai.json(), { error: 'provider_unavailable' });
    const replicate = await call(s, 'GET', '/studio-api/serve/replicate/v1/predictions/abc123');
    assert.equal(replicate.status, 503);
    assert.deepEqual(await replicate.json(), { error: 'provider_unavailable' });
    assert.equal(upstream.calls.length, 0);
  } finally { await s.close(); }
});

test('proxy: a missing, unknown or non-access bearer is 401 invalid_token before any route or key check', async () => {
  const upstream = upstreamStub();
  const s = await startProxy({ upstream });
  try {
    const none = await call(s, 'POST', '/studio-api/serve/openai/v1/responses', { token: null, headers: { 'content-type': 'application/json' }, body: '{"model":"gpt-6-luna"}' });
    assert.equal(none.status, 401);
    assert.deepEqual(await none.json(), { error: 'invalid_token' });
    assert.match(none.headers.get('www-authenticate') ?? '', /invalid_token/);
    const unknown = await call(s, 'GET', '/studio-api/serve/replicate/v1/predictions/abc123', { token: TOKEN_UNKNOWN });
    assert.equal(unknown.status, 401);
    assert.deepEqual(await unknown.json(), { error: 'invalid_token' });
    const refresh = await call(s, 'GET', '/studio-api/serve/replicate/v1/predictions/abc123', { token: TOKEN_REFRESH });
    assert.equal(refresh.status, 401);
    assert.equal(upstream.calls.length, 0);
  } finally { await s.close(); }
});

test('proxy: an upstream SSE stream reaches the client chunk by chunk; the first chunk arrives before the upstream sends the rest', async () => {
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const upstream = upstreamStub(() => ({ type: 'text/event-stream', body: new ReadableStream({
    async start(controller) {
      controller.enqueue(enc('data: one\n\n'));
      await gate;
      controller.enqueue(enc('data: two\n\n'));
      controller.enqueue(enc('data: three\n\n'));
      controller.close();
    },
  }) }));
  const s = await startProxy({ upstream });
  try {
    const res = await jsonCall(s, '/studio-api/serve/openai/v1/responses', { model: 'gpt-6-luna', stream: true });
    assert.equal(res.status, 200);
    assert.equal(res.headers.get('content-type'), 'text/event-stream');
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    const first = await within(reader.read(), 5000, 'first SSE chunk');
    assert.equal(decoder.decode(first.value), 'data: one\n\n');
    release();
    let text = '';
    for (;;) {
      const { done, value } = await within(reader.read(), 5000, 'SSE chunk');
      if (done) break;
      text += decoder.decode(value);
    }
    assert.equal(text, 'data: two\n\ndata: three\n\n');
  } finally { release(); await s.close(); }
});

test('proxy: one JSON log line per request with provider, path, model, status, ms and bytes; no token, prompt or body', async () => {
  const upstream = upstreamStub(() => ({ body: '{"id":"resp_secret_out"}', type: 'application/json' }));
  const s = await startProxy({ upstream });
  try {
    await jsonCall(s, '/studio-api/serve/openai/v1/responses', { model: 'gpt-6-luna', input: 'PROMPT_SECRET_TEXT' });
    assert.equal(s.logs.length, 1);
    const entry = s.logs[0];
    assert.equal(entry.provider, 'openai');
    assert.equal(entry.path, 'v1/responses');
    assert.equal(entry.model, 'gpt-6-luna');
    assert.equal(entry.status, 200);
    assert.equal(typeof entry.ms, 'number');
    assert.equal(entry.bytes, '{"id":"resp_secret_out"}'.length);
    const line = JSON.stringify(entry);
    for (const secret of [TOKEN_A, sha(TOKEN_A), OPENAI_KEY, 'PROMPT_SECRET_TEXT', 'resp_secret_out']) assert.equal(line.includes(secret), false);
  } finally { await s.close(); }
});

test('no store: the proxy takes no store, its code has no write path, and a request touches only verify and the upstream', async () => {
  const code = (await readFile(new URL('./local-serve.mjs', import.meta.url), 'utf8'))
    .split('\n').filter(line => !line.trim().startsWith('//')).join('\n');
  assert.equal(/\bstore\b/i.test(code.replace(/'no-store'/g, '')), false);
  assert.equal(/writeFile|appendFile|createWriteStream|mkdir|node:fs|\.insert\(|\.upsert\(|\.rpc\(/.test(code), false);
  let verifyCalls = 0;
  const verify = async () => { verifyCalls++; return { person: 'owner-a', user_id: 'sa-user-1', scopes: ['media:write'], resource: 'https://sa.test/mcp' }; };
  const upstream = upstreamStub();
  const s = await startProxy({ upstream, verify });
  try {
    assert.equal((await jsonCall(s, '/studio-api/serve/openai/v1/responses', { model: 'gpt-6-luna' })).status, 200);
    assert.equal(verifyCalls, 1);
    assert.equal(upstream.calls.length, 1);
  } finally { await s.close(); }
});
