import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createFileExploreStore } from '../explore-images.mjs';
import { createServeExplore } from './serve-explore.mjs';

const TOKEN = 'tok-SECRET-bearer-value';
const ORIGIN = 'https://morpheuswire.test/';
const PNG = Buffer.from([0x89, 0x50, 0x4e, 0x47, 1, 2, 3, 4]);
const ID_A = 'ex_0123456789ab';
const ID_B = 'ex_fedcba987654';
const tempDir = () => mkdtemp(path.join(tmpdir(), 'serve-explore-'));

const okBody = () => ({
  images: [
    { id: ID_A, label: 'Julie', prompt: 'julie full figure', subject: 'Julie', mime_type: 'image/png', data_base64: PNG.toString('base64') },
    { id: ID_B, label: 'Cover look', prompt: 'cover look', mime_type: 'image/png', data_base64: PNG.toString('base64') },
  ],
});

// A fake fetch that answers with the given status and body (JSON), and records each call.
function fakeFetch({ status = 200, body = okBody(), throws = null } = {}) {
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url, init, body: init?.body ? JSON.parse(init.body) : null });
    if (throws) throw throws;
    return { ok: status >= 200 && status < 300, status, json: async () => body };
  };
  return { calls, fetchImpl };
}

function setup({ fetch = fakeFetch(), token = async () => TOKEN, saveToProject, dir, log = () => {} } = {}) {
  const logs = [];
  const saved = [];
  const store = createFileExploreStore(dir);
  const serve = createServeExplore({
    origin: ORIGIN, token, store,
    saveToProject: saveToProject ?? (async args => { saved.push(args); }),
    log: line => { logs.push(line); log(line); },
    fetchImpl: fetch.fetchImpl, timeoutMs: 5000,
  });
  return { serve, store, saved, logs, fetch };
}

async function failure(promise) {
  try { await promise; } catch (error) { return error; }
  assert.fail('expected a rejection');
}

test('happy path: two pictures, saved under the same ids, sent with the bearer and base64 references, kinds stripped', async () => {
  const dir = await tempDir();
  const fetch = fakeFetch();
  const { serve, store, saved } = setup({ fetch, dir });
  const refBytes = Buffer.from([9, 8, 7]);
  const out = await serve({
    person: 'local', project: 'julie-opening',
    prompts: [
      { label: 'Julie', prompt: 'julie full figure', kind: 'cast', references: [{ bytes: refBytes, type: 'image/jpeg' }, { bytes: Buffer.alloc(0) }] },
      { label: 'Cover look', prompt: 'cover look', kind: 'cover' },
    ],
  });

  // The request: the cloud route on the origin, the bearer, the contract body, no kind, base64 references.
  assert.equal(fetch.calls.length, 1);
  assert.equal(fetch.calls[0].url, 'https://morpheuswire.test/studio-api/serve/explore-images');
  assert.equal(fetch.calls[0].init.method, 'POST');
  assert.equal(fetch.calls[0].init.headers.Authorization, 'Bearer ' + TOKEN);
  const sent = fetch.calls[0].body;
  assert.equal(sent.project, 'julie-opening');
  assert.equal(sent.prompts.length, 2);
  assert.equal(sent.prompts.some(p => 'kind' in p), false, 'kind never leaves this machine');
  assert.deepEqual(sent.prompts[0].references, [{ mime_type: 'image/jpeg', data_base64: refBytes.toString('base64') }]);
  assert.equal('references' in sent.prompts[1], false, 'no references key when there are none');

  // The result: same shape as makeExploreImages.
  assert.deepEqual(out.map(o => o.id), [ID_A, ID_B]);
  assert.equal(out[0].url, '/studio-api/explore/' + ID_A);
  assert.equal(out[0].label, 'Julie');
  assert.equal(out[0].prompt, 'julie full figure');
  assert.equal(out[0].subject, 'Julie');
  assert.equal('subject' in out[1], false);

  // The local store holds both PNGs under the same ids, so GET /studio-api/explore/:id still works.
  for (const id of [ID_A, ID_B]) {
    const file = await store.read({ person: 'local', id });
    assert.ok(file, id);
    assert.deepEqual(await readFile(file.path), PNG);
  }

  // The project copy: kinds from the callers, readable names.
  assert.deepEqual(saved.map(s => s.kind), ['cast', 'cover']);
  assert.deepEqual(saved.map(s => s.name), ['julie-ex-0123456789ab.png', 'cover-look-ex-fedcba987654.png']);
  assert.deepEqual(saved.map(s => s.id), [ID_A, ID_B]);
  assert.ok(saved.every(s => s.project === 'julie-opening' && s.png.equals(PNG)));
});

test('a prompt without a kind gets cover for look/style/cover words and exports otherwise', async () => {
  const dir = await tempDir();
  const body = { images: [
    { id: ID_A, label: 'Key frame in the story look', mime_type: 'image/png', data_base64: PNG.toString('base64') },
    { id: ID_B, label: 'Warehouse', mime_type: 'image/png', data_base64: PNG.toString('base64') },
  ] };
  const { serve, saved } = setup({ fetch: fakeFetch({ body }), dir });
  await serve({ person: 'local', project: 'p', prompts: [{ label: 'Key frame in the story look', prompt: 'a' }, { label: 'Warehouse', prompt: 'b' }] });
  assert.deepEqual(saved.map(s => s.kind), ['cover', 'exports']);
});

test('no token: explore_not_connected and no request is made', async () => {
  const dir = await tempDir();
  const fetch = fakeFetch();
  const { serve } = setup({ fetch, dir, token: async () => null });
  const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b' }] }));
  assert.equal(err.code, 'explore_not_connected');
  assert.equal(err.message, 'Connect Morpheus to make pictures.');
  assert.equal(fetch.calls.length, 0);
});

test('a refused connector token (401 connector_not_connected) is explore_not_connected, with no request', async () => {
  const dir = await tempDir();
  const fetch = fakeFetch();
  const { serve } = setup({ fetch, dir, token: async () => { throw Object.assign(new Error('connector_not_connected'), { status: 401 }); } });
  const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b' }] }));
  assert.equal(err.code, 'explore_not_connected');
  assert.equal(fetch.calls.length, 0);
});

test('401 from the cloud is explore_not_connected and asks the person to reconnect; the token is in no message', async () => {
  const dir = await tempDir();
  const { serve } = setup({ fetch: fakeFetch({ status: 401, body: { error: 'invalid_token' } }), dir });
  const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b' }] }));
  assert.equal(err.code, 'explore_not_connected');
  assert.match(err.message, /Reconnect Morpheus/);
  assert.doesNotMatch(err.message, new RegExp(TOKEN));
});

test('403 insufficient_scope and invalid_audience are explore_not_connected', async () => {
  for (const error of ['insufficient_scope', 'invalid_audience']) {
    const dir = await tempDir();
    const { serve } = setup({ fetch: fakeFetch({ status: 403, body: { error } }), dir });
    const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b' }] }));
    assert.equal(err.code, 'explore_not_connected', error);
  }
});

test('a network error is explore_unreachable, and the error does not carry the token', async () => {
  const dir = await tempDir();
  const { serve } = setup({ fetch: fakeFetch({ throws: new TypeError('fetch failed') }), dir });
  const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b' }] }));
  assert.equal(err.code, 'explore_unreachable');
  assert.doesNotMatch(String(err.message), new RegExp(TOKEN));
});

test('a timeout is explore_unreachable', async () => {
  const dir = await tempDir();
  // A request that never answers until its signal aborts.
  const fetchImpl = (url, init) => new Promise((_resolve, reject) => {
    init.signal.addEventListener('abort', () => reject(init.signal.reason ?? new Error('aborted')));
  });
  const store = createFileExploreStore(dir);
  const serve = createServeExplore({ origin: ORIGIN, token: async () => TOKEN, store, fetchImpl, timeoutMs: 20 });
  const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b' }] }));
  assert.equal(err.code, 'explore_unreachable');
});

test('502 explore_failed is explore_failed; 503 explore_unavailable is explore_unavailable', async () => {
  const cases = [
    [502, { error: 'explore_failed' }, 'explore_failed'],
    [503, { error: 'explore_unavailable' }, 'explore_unavailable'],
    [400, { error: 'invalid_request' }, 'explore_failed'],
  ];
  for (const [status, body, code] of cases) {
    const dir = await tempDir();
    const { serve } = setup({ fetch: fakeFetch({ status, body }), dir });
    const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b' }] }));
    assert.equal(err.code, code, String(status));
  }
});

test('503 auth_unavailable, 503 local_serve_unavailable and a bare 500 are explore_unreachable', async () => {
  const cases = [
    [503, { error: 'auth_unavailable' }],
    [503, { error: 'local_serve_unavailable' }],
    [500, {}],
  ];
  for (const [status, body] of cases) {
    const dir = await tempDir();
    const { serve } = setup({ fetch: fakeFetch({ status, body }), dir });
    const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b' }] }));
    assert.equal(err.code, 'explore_unreachable', JSON.stringify(body));
  }
});

test('the token appears in no error message across every failure path', async () => {
  const cases = [
    { token: async () => null },
    { fetch: fakeFetch({ status: 401, body: { error: 'invalid_token' } }) },
    { fetch: fakeFetch({ status: 502, body: { error: 'explore_failed' } }) },
    { fetch: fakeFetch({ throws: new Error('socket hang up ' + TOKEN) }) },
    { fetch: fakeFetch({ status: 200, body: { images: [] } }) },
  ];
  for (const scenario of cases) {
    const dir = await tempDir();
    const { serve } = setup({ dir, ...scenario });
    const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b' }] }));
    assert.doesNotMatch(String(err.message), new RegExp(TOKEN));
  }
});

test('a picture the explore route cannot serve (bad id) fails the call and saves nothing', async () => {
  const dir = await tempDir();
  const body = { images: [{ id: 'bad-id', label: 'x', mime_type: 'image/png', data_base64: PNG.toString('base64') }] };
  const { serve, store, saved } = setup({ fetch: fakeFetch({ body }), dir });
  const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'x', prompt: 'y' }] }));
  assert.equal(err.code, 'explore_failed');
  assert.equal(saved.length, 0);
  assert.equal(await store.read({ person: 'local', id: 'bad-id' }), null);
});

test('saveToProject throwing does not fail the call: both pictures come back, the failure is logged', async () => {
  const dir = await tempDir();
  const logs = [];
  const { serve, store } = setup({
    fetch: fakeFetch(), dir,
    saveToProject: async () => { throw new Error('disk full'); },
    log: line => logs.push(line),
  });
  const out = await serve({ person: 'local', project: 'p', prompts: [{ label: 'Julie', prompt: 'a' }, { label: 'Cover look', prompt: 'b' }] });
  assert.deepEqual(out.map(o => o.id), [ID_A, ID_B]);
  for (const id of [ID_A, ID_B]) assert.ok(await store.read({ person: 'local', id }), id);
  assert.equal(logs.length, 2);
  assert.equal(logs[0].explore_save, 'fail');
  assert.equal(logs[0].error, 'disk full');
});

test('the cloud per-image usd reaches store.save; a non-number (string, null, missing, NaN) becomes null', async () => {
  const dir = await tempDir();
  const saves = [];
  const spyStore = createFileExploreStore(dir);
  const store = { read: spyStore.read, save: async args => { saves.push(args); await spyStore.save(args); } };
  const body = { images: [
    { id: ID_A, label: 'Julie', mime_type: 'image/png', data_base64: PNG.toString('base64'), usd: 0.04 },
    { id: ID_B, label: 'Cover look', mime_type: 'image/png', data_base64: PNG.toString('base64'), usd: '0.04' },
    { id: 'ex_111111111111', label: 'C', mime_type: 'image/png', data_base64: PNG.toString('base64'), usd: null },
    { id: 'ex_222222222222', label: 'D', mime_type: 'image/png', data_base64: PNG.toString('base64') },
    { id: 'ex_333333333333', label: 'E', mime_type: 'image/png', data_base64: PNG.toString('base64'), usd: NaN },
  ] };
  const serve = createServeExplore({ origin: ORIGIN, token: async () => TOKEN, store, fetchImpl: fakeFetch({ body }).fetchImpl, timeoutMs: 5000 });
  const out = await serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b' }] });
  assert.equal(out.length, 5);
  assert.deepEqual(saves.map(s => s.usd), [0.04, null, null, null, null]);
  assert.ok(saves.every(s => s.outputTokens === null), 'output tokens are not reported by the cloud');
  // The local cost.log row carries the usd that was passed in.
  const rows = (await readFile(path.join(dir, 'cost.log'), 'utf8')).trim().split('\n').map(line => JSON.parse(line));
  assert.deepEqual(rows.map(r => r.usd), [0.04, null, null, null, null]);
});

test('no prompts is explore_failed with no request', async () => {
  const dir = await tempDir();
  const fetch = fakeFetch();
  const { serve } = setup({ fetch, dir });
  const err = await failure(serve({ person: 'local', project: 'p', prompts: [] }));
  assert.equal(err.code, 'explore_failed');
  assert.equal(fetch.calls.length, 0);
});

test('more than six prompts are cut to six and more than four references to four', async () => {
  const dir = await tempDir();
  const fetch = fakeFetch({ body: { images: [] } });
  const { serve } = setup({ fetch, dir });
  const refs = Array.from({ length: 6 }, () => ({ bytes: Buffer.from([1]) }));
  const prompts = Array.from({ length: 8 }, (_, i) => ({ label: 'L' + i, prompt: 'p', references: refs }));
  await failure(serve({ person: 'local', project: 'p', prompts }));   // an empty answer is explore_failed
  const sent = fetch.calls[0].body.prompts;
  assert.equal(sent.length, 6);
  assert.equal(sent[0].references.length, 4);
});
