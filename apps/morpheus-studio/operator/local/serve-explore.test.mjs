import '../test-fast-image-gate.mjs';
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, readdir } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import sharp from 'sharp';
import { createFileExploreStore } from '../explore-images.mjs';
import * as serveExplore from './serve-explore.mjs';
import { createServeExplore, providerFetch, startProviderLoopback, ProviderProxyError } from './serve-explore.mjs';

// No real provider is ever called: every cloud answer comes from the fake route below.
const TOKEN = 'tok-SECRET-bearer-value';
const FRESH = 'tok-SECRET-fresh-value';
const ORIGIN = 'https://morpheuswire.test/';
const SERVE = 'https://morpheuswire.test/studio-api/serve/';
const DELIVERY = 'https://replicate.delivery/out.png';
const FRAME = 'Visual frame from the story, faithful to the target medium (live action, animation, 3D/Unreal render, or stylistic art): ';
const PNG_OPENAI = Buffer.from([0x89, 0x50, 0x4e, 0x47, 1, 2, 3, 4]); // the OpenAI answer is used as it comes
// Replicate's picture goes through sharp, so it must be a real PNG.
const PNG_REPLICATE = await sharp({ create: { width: 2, height: 2, channels: 3, background: { r: 200, g: 30, b: 30 } } }).png().toBuffer();
const tempDir = () => mkdtemp(path.join(tmpdir(), 'serve-explore-'));

const openaiOk = (tokens = 1000) => Response.json({ data: [{ b64_json: PNG_OPENAI.toString('base64') }], usage: { output_tokens: tokens } });
const replicateOk = () => Response.json({ status: 'succeeded', output: [DELIVERY] });

// The default cloud: OpenAI generations and edits, Replicate predictions, and the Replicate picture download.
function defaultRoute(url, init) {
  if (url === DELIVERY) return new Response(PNG_REPLICATE);
  if (url.startsWith(SERVE + 'openai/')) return openaiOk();
  if (url.startsWith(SERVE + 'replicate/')) return replicateOk();
  return new Response('not found', { status: 404 });
}

// setup() returns the serve function, the local store, the project copies, the logs, and every call the cloud fetch saw.
function setup({ route = defaultRoute, token = async () => TOKEN, saveToProject, dir, timeoutMs = 5000, log } = {}) {
  const cloudCalls = [];
  const logs = [];
  const saved = [];
  const fetchImpl = async (url, init) => {
    cloudCalls.push({ url, init });
    return route(url, init, cloudCalls);
  };
  const store = createFileExploreStore(dir);
  const serve = createServeExplore({
    origin: ORIGIN,
    token,
    store,
    saveToProject: saveToProject ?? (async args => { saved.push(args); }),
    log: line => { logs.push(line); log?.(line); },
    fetchImpl,
    timeoutMs,
  });
  return { serve, store, saved, logs, cloudCalls };
}

async function failure(promise) {
  try { await promise; } catch (error) { return error; }
  assert.fail('expected a rejection');
}

const bearerOf = call => new Headers(call.init.headers).get('authorization');
const proxiedCalls = calls => calls.filter(c => c.url !== DELIVERY);

test('the module exports the forwarder too, so server.mjs reaches it through local.*', () => {
  assert.equal(serveExplore.providerFetch, providerFetch);
  assert.equal(serveExplore.startProviderLoopback, startProviderLoopback);
  assert.equal(serveExplore.ProviderProxyError, ProviderProxyError);
  assert.equal(typeof serveExplore.createServeExplore, 'function');
});

test('the factory refuses a missing origin, token or store', async () => {
  const store = createFileExploreStore(await tempDir());
  assert.throws(() => createServeExplore({ token: async () => TOKEN, store }), /serve_origin_required/);
  assert.throws(() => createServeExplore({ origin: ORIGIN, store }), /serve_token_required/);
  assert.throws(() => createServeExplore({ origin: ORIGIN, token: async () => TOKEN }), /serve_store_required/);
});

test('happy path: a reference picture (Nano Banana 2.1) and a text-only picture (Z-Image Turbo) both go through the cloud proxy with the bearer; saved under the same ids; kinds stripped', async () => {
  const dir = await tempDir();
  const { serve, store, saved, cloudCalls } = setup({ dir });
  const out = await serve({
    person: 'local', project: 'julie-opening',
    prompts: [
      { label: 'Julie', prompt: 'julie full figure', kind: 'cast', subject: 'Julie', references: [{ bytes: Buffer.from([9, 8, 7]), type: 'image/jpeg' }] },
      { label: 'Cover look', prompt: 'cover look', kind: 'cover' },
    ],
  });

  // Every cloud call is under the serve origin, and carries the bearer; the Replicate picture download is a plain URL.
  const calls = proxiedCalls(cloudCalls);
  assert.equal(calls.length, 2, 'one Nano Banana 2.1 prediction and one Z-Image Turbo prediction');
  assert.ok(calls.every(c => c.url.startsWith(SERVE)), 'every provider call goes to the cloud proxy');
  assert.ok(calls.every(c => bearerOf(c) === 'Bearer ' + TOKEN), 'the Connect Morpheus bearer is sent');
  assert.ok(calls.every(c => !new Headers(c.init.headers).has('x-api-key')));
  const edit = calls.find(c => c.url === SERVE + 'replicate/v1/models/google/nano-banana-2.1/predictions');
  assert.ok(edit, 'the references go to Nano Banana 2.1 on Replicate through the proxy');
  const editBody = JSON.parse(edit.init.body);
  assert.deepEqual(Object.keys(editBody), ['input']);
  assert.equal(editBody.input.image_input.length, 1);
  assert.ok(!('kind' in editBody.input), 'kind never leaves this machine');
  const replicate = calls.find(c => c.url === SERVE + 'replicate/v1/models/prunaai/z-image-turbo/predictions');
  assert.ok(replicate, 'a prompt without references goes to Z-Image Turbo on Replicate through the proxy');
  assert.deepEqual(Object.keys(JSON.parse(replicate.init.body)), ['input']);
  assert.ok(cloudCalls.some(c => c.url === DELIVERY), 'the Replicate picture is downloaded from its delivery URL');

  // The result: same shape as makeExploreImages, with the poured prompt frame.
  assert.equal(out.length, 2);
  assert.match(out[0].id, /^ex_[0-9a-f]{12}$/);
  assert.equal(out[0].url, '/studio-api/explore/' + out[0].id);
  assert.equal(out[0].label, 'Julie');
  assert.equal(out[0].prompt, FRAME + 'julie full figure');
  assert.equal(out[0].subject, 'Julie');
  assert.equal('subject' in out[1], false);

  // The local store holds both PNGs under the ids made here, so GET /studio-api/explore/:id still works.
  const julie = await store.read({ person: 'local', id: out[0].id });
  assert.equal((await readFile(julie.path)).subarray(0, 4).toString('hex'), '89504e47', 'the Nano Banana picture is a PNG');
  const cover = await store.read({ person: 'local', id: out[1].id });
  assert.equal((await readFile(cover.path)).subarray(0, 4).toString('hex'), '89504e47', 'the Z-Image picture is a PNG');

  // The project copy: kinds from the callers, readable names, the same ids.
  const julieSaved = saved.find(s => s.id === out[0].id);
  const coverSaved = saved.find(s => s.id === out[1].id);
  assert.equal(saved.length, 2);
  assert.equal(julieSaved.kind, 'cast');
  assert.equal(julieSaved.name, `julie-${out[0].id.replace(/_/g, '-')}.png`);
  assert.equal(coverSaved.kind, 'cover');
  assert.equal(coverSaved.name, `cover-look-${out[1].id.replace(/_/g, '-')}.png`);
  assert.ok(saved.every(s => s.project === 'julie-opening'));
  assert.equal(julieSaved.png.subarray(0, 4).toString('hex'), '89504e47');
});

test('a prompt without a kind gets cover for look/style/cover words and exports otherwise', async () => {
  const dir = await tempDir();
  const { serve, saved } = setup({ dir });
  await serve({ person: 'local', project: 'p', prompts: [{ label: 'Key frame in the story look', prompt: 'a' }, { label: 'Warehouse', prompt: 'b' }] });
  const byLabel = Object.fromEntries(saved.map(s => [s.name.split('-ex-')[0], s.kind]));
  assert.equal(byLabel['key-frame-in-the-story-look'], 'cover');
  assert.equal(byLabel.warehouse, 'exports');
});

test('no token: explore_not_connected and no request is made', async () => {
  const { serve, cloudCalls } = setup({ dir: await tempDir(), token: async () => null });
  const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b' }] }));
  assert.equal(err.code, 'explore_not_connected');
  assert.equal(err.message, 'Connect Morpheus to make pictures.');
  assert.equal(cloudCalls.length, 0);
});

test('a refused connector token (401 connector_not_connected) is explore_not_connected, with no request', async () => {
  const { serve, cloudCalls } = setup({
    dir: await tempDir(),
    token: async () => { throw Object.assign(new Error('connector_not_connected'), { status: 401 }); },
  });
  const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b' }] }));
  assert.equal(err.code, 'explore_not_connected');
  assert.equal(cloudCalls.length, 0);
});

test('a token read that fails for any other reason is explore_unreachable, with no request', async () => {
  const { serve, cloudCalls } = setup({ dir: await tempDir(), token: async () => { throw new Error('vault locked ' + TOKEN); } });
  const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b' }] }));
  assert.equal(err.code, 'explore_unreachable');
  assert.doesNotMatch(err.message, new RegExp(TOKEN));
  assert.equal(cloudCalls.length, 0);
});

test('401 from the cloud asks for one fresh bearer; a refused refresh is explore_not_connected asking to reconnect; the token is in no message', async () => {
  const tokenCalls = [];
  const { serve } = setup({
    dir: await tempDir(),
    route: () => new Response(JSON.stringify({ error: 'invalid_token' }), { status: 401 }),
    token: async (opts = {}) => { tokenCalls.push(opts.refresh === true); return TOKEN; },
  });
  const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b' }] }));
  assert.equal(err.code, 'explore_not_connected');
  assert.match(err.message, /Reconnect Morpheus/);
  assert.doesNotMatch(err.message, new RegExp(TOKEN));
  assert.ok(tokenCalls.includes(true), 'the refresh was asked for');
});

test('a 401 then a fresh bearer: the call retries with the new bearer and succeeds', async () => {
  const dir = await tempDir();
  let refused = false;
  const { serve, cloudCalls } = setup({
    dir,
    route: (url, init) => {
      if (url === DELIVERY) return new Response(PNG_REPLICATE);
      if (!refused) { refused = true; return new Response('', { status: 401 }); }
      return url.startsWith(SERVE + 'openai/') ? openaiOk() : replicateOk();
    },
    token: async ({ refresh } = {}) => (refresh ? FRESH : TOKEN),
  });
  const out = await serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b' }] });
  assert.equal(out.length, 1);
  const calls = proxiedCalls(cloudCalls);
  assert.equal(bearerOf(calls[0]), 'Bearer ' + TOKEN);
  assert.equal(bearerOf(calls[1]), 'Bearer ' + FRESH);
});

test('403 not_allowed is explore_not_connected', async () => {
  const { serve } = setup({
    dir: await tempDir(),
    route: () => new Response(JSON.stringify({ error: 'not_allowed' }), { status: 403 }),
  });
  const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b' }] }));
  assert.equal(err.code, 'explore_not_connected');
});

test('403 not_allowed on z-image-turbo or nano-banana-2.1 falls back to prunaai/p-image when the cloud allow-list only permits p-image', async () => {
  const dir = await tempDir();
  const { serve, cloudCalls } = setup({
    dir,
    route: (url) => {
      if (url === DELIVERY) return new Response(PNG_REPLICATE);
      if (url.endsWith('/v1/models/prunaai/p-image/predictions')) return replicateOk();
      return new Response(JSON.stringify({ error: 'not_allowed' }), { status: 403 });
    },
  });
  const out = await serve({
    person: 'local',
    project: 'p',
    prompts: [
      { label: 'Sketch', prompt: 'a blue door', size: '1024x1536' },
      { label: 'Ref sketch', prompt: 'julie at the door', size: '1536x1024', references: [{ bytes: Buffer.from([1, 2, 3]) }] },
    ],
  });
  assert.equal(out.length, 2);
  const pImageCalls = cloudCalls.filter(c => c.url === SERVE + 'replicate/v1/models/prunaai/p-image/predictions');
  assert.equal(pImageCalls.length, 2);
  const ratios = pImageCalls.map(c => JSON.parse(c.init.body).input.aspect_ratio).sort();
  assert.deepEqual(ratios, ['16:9', '9:16']);
});

test('a network error is explore_unreachable, and the error does not carry the token', async () => {
  const { serve } = setup({
    dir: await tempDir(),
    route: () => { throw new TypeError('fetch failed ' + TOKEN); },
  });
  const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b' }] }));
  assert.equal(err.code, 'explore_unreachable');
  assert.doesNotMatch(String(err.message), new RegExp(TOKEN));
});

test('a timeout is explore_unreachable', async () => {
  const route = (url, init) => new Promise((_resolve, reject) => {
    init.signal.addEventListener('abort', () => reject(init.signal.reason ?? new Error('aborted')));
  });
  const { serve } = setup({ dir: await tempDir(), route, timeoutMs: 20 });
  const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b' }] }));
  assert.equal(err.code, 'explore_unreachable');
});

test('a cloud 400 is explore_failed; a cloud 502 (any 5xx) is explore_unreachable', async () => {
  for (const [status, body, code] of [[400, { error: 'invalid_request' }, 'explore_failed'], [502, { error: 'explore_failed' }, 'explore_unreachable']]) {
    const { serve } = setup({
      dir: await tempDir(),
      route: () => new Response(JSON.stringify(body), { status }),
    });
    const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b', references: [{ bytes: Buffer.from([1]) }] }] }));
    assert.equal(err.code, code, String(status));
  }
});

test('a cloud 503 provider_unavailable is explore_unavailable, in the string form and the object form', async () => {
  for (const body of [{ error: 'provider_unavailable' }, { error: { code: 'provider_unavailable' } }]) {
    const { serve } = setup({
      dir: await tempDir(),
      route: () => new Response(JSON.stringify(body), { status: 503 }),
    });
    const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b', references: [{ bytes: Buffer.from([1]) }] }] }));
    assert.equal(err.code, 'explore_unavailable', JSON.stringify(body));
    assert.equal(err.message, 'Image examples are not available right now.');
  }
});

test('a 503 that is not provider_unavailable (auth_unavailable) and a bare 500 are explore_unreachable', async () => {
  const cases = [
    [503, { error: 'auth_unavailable' }],
    [500, {}],
  ];
  for (const [status, body] of cases) {
    const { serve } = setup({
      dir: await tempDir(),
      route: () => new Response(JSON.stringify(body), { status }),
    });
    const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b', references: [{ bytes: Buffer.from([1]) }] }] }));
    assert.equal(err.code, 'explore_unreachable', JSON.stringify(body));
  }
});

test('the token appears in no error message across every failure path', async () => {
  const cases = [
    { token: async () => null },
    { route: () => new Response(JSON.stringify({ error: 'invalid_token' }), { status: 401 }) },
    { route: () => new Response(JSON.stringify({ error: 'explore_failed' }), { status: 502 }) },
    { route: () => { throw new Error('socket hang up ' + TOKEN); } },
    { route: () => Response.json({ data: [] }) },
  ];
  for (const scenario of cases) {
    const { serve } = setup({ dir: await tempDir(), ...scenario });
    const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b', references: [{ bytes: Buffer.from([1]) }] }] }));
    assert.doesNotMatch(String(err.message), new RegExp(TOKEN));
  }
});

test('an answer without picture data fails the call and saves nothing', async () => {
  const dir = await tempDir();
  const { serve, saved } = setup({ dir, route: () => Response.json({ data: [{}] }) });
  const err = await failure(serve({ person: 'local', project: 'p', prompts: [{ label: 'x', prompt: 'y', references: [{ bytes: Buffer.from([1]) }] }] }));
  assert.equal(err.code, 'explore_failed');
  assert.equal(saved.length, 0);
  assert.deepEqual(await readdir(dir), []);
});

test('saveToProject throwing does not fail the call: both pictures come back, the failure is logged', async () => {
  const dir = await tempDir();
  const { serve, store, logs } = setup({
    dir,
    saveToProject: async () => { throw new Error('disk full'); },
  });
  const out = await serve({ person: 'local', project: 'p', prompts: [{ label: 'Julie', prompt: 'a' }, { label: 'Cover look', prompt: 'b' }] });
  assert.equal(out.length, 2);
  for (const img of out) assert.ok(await store.read({ person: 'local', id: img.id }), img.id);
  assert.equal(logs.length, 2);
  assert.equal(logs[0].explore_save, 'fail');
  assert.equal(logs[0].error, 'disk full');
});

test('usage stays local: the usd computed here reaches store.save and cost.log; Nano Banana 1K is 0.0336 and Z-Image up to 1 MP is 0.005', async () => {
  const dir = await tempDir();
  const saves = [];
  const base = createFileExploreStore(dir);
  const store = { read: base.read, save: async args => { saves.push(args); await base.save(args); } };
  const serve = createServeExplore({
    origin: ORIGIN, token: async () => TOKEN, store, fetchImpl: async (url, init) => defaultRoute(url, init), timeoutMs: 5000,
  });
  const out = await serve({
    person: 'local', project: 'p',
    prompts: [
      { label: 'Julie', prompt: 'a', references: [{ bytes: Buffer.from([1]) }] }, // Nano Banana 2.1 1K
      { label: 'Warehouse', prompt: 'b' },                                        // Z-Image Turbo up to 1 MP
    ],
  });
  assert.equal(out.length, 2);
  const nano = saves.find(s => s.label === 'Julie');
  const zImage = saves.find(s => s.label === 'Warehouse');
  assert.equal(nano.outputTokens, null);
  assert.equal(nano.usd, 0.0336);
  assert.equal(zImage.usd, 0.005);
  const rows = (await readFile(path.join(dir, 'cost.log'), 'utf8')).trim().split('\n').map(line => JSON.parse(line));
  assert.equal(rows.length, 2);
  assert.ok(rows.some(r => r.usd === 0.0336), 'the Nano Banana row is in the local cost.log');
  assert.ok(rows.some(r => r.usd === 0.005), 'the Z-Image row is in the local cost.log');
});

test('a Z-Image prompt records its published 0.005 usd and null output_tokens in the local store', async () => {
  const dir = await tempDir();
  const { serve, saved } = setup({ dir });
  await serve({ person: 'local', project: 'p', prompts: [{ label: 'a', prompt: 'b' }] });
  const rows = (await readFile(path.join(dir, 'cost.log'), 'utf8')).trim().split('\n').map(line => JSON.parse(line));
  assert.equal(rows[0].usd, 0.005);
  assert.equal(rows[0].output_tokens, null);
  assert.equal(saved.length, 1);
});

test('no prompts is explore_failed with no request', async () => {
  const { serve, cloudCalls } = setup({ dir: await tempDir() });
  const err = await failure(serve({ person: 'local', project: 'p', prompts: [] }));
  assert.equal(err.code, 'explore_failed');
  assert.equal(cloudCalls.length, 0);
});

test('more than six prompts are cut to six and more than four references to four', async () => {
  const dir = await tempDir();
  const { serve, cloudCalls } = setup({ dir });
  const refs = Array.from({ length: 6 }, () => ({ bytes: Buffer.from([1]) }));
  const prompts = Array.from({ length: 8 }, (_, i) => ({ label: 'L' + i, prompt: 'p', references: refs }));
  const out = await serve({ person: 'local', project: 'p', prompts });
  assert.equal(out.length, 6);
  const edits = cloudCalls.filter(c => c.url === SERVE + 'replicate/v1/models/google/nano-banana-2.1/predictions');
  assert.equal(edits.length, 6);
  for (const call of edits) assert.equal(JSON.parse(call.init.body).input.image_input.length, 4);
});
