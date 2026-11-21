import test from 'node:test';
import assert from 'node:assert/strict';
import { randomBytes } from 'node:crypto';
import express from 'express';
import sharp from 'sharp';
import { media, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { sealer } from '../src/core/providers.js';
import { verifyOutput } from '../src/core/execution/provider-output.js';
import { ROUTES, providerArguments } from '../src/core/execution/routes.js';
import { REPLICATE_NANO_MODEL, nanoBananaInput, predictionStatus, replicateImages, viaReplicate } from '../src/core/execution/replicate-images.js';
import { FLARE_ENDPOINT, PLATFORM_AS, higgsfieldPlatform, memoryMediaStore, platformMcpHandler } from '../scripts/dev-higgsfield-platform.mjs';

// Nano Banana 2.1 on Replicate (Nik 2026-10-31). Every Replicate call goes to a mocked fetch: nothing reaches the network, nothing is spent.
const TOKEN = 'r8_test_token';
const PREDICT = 'https://api.replicate.com/v1/models/google/nano-banana-2.1/predictions';
const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

// A mocked Replicate: file uploads, prediction create and read; signed storage URLs read through `read`. Anything else fails the test.
function replicateFetch({ create = () => json(201, { id: 'pred0abc123xyz', status: 'starting' }), prediction = () => ({ status: 'processing' }), read = null } = {}) {
  const calls = [];
  let files = 0;
  const fetchImpl = async (url, init = {}) => {
    const u = new URL(url);
    const body = typeof init.body === 'string' ? JSON.parse(init.body) : init.body;
    calls.push({ method: init.method || 'GET', url: u.href, headers: init.headers || {}, body });
    if (u.href === PREDICT && init.method === 'POST') return create(body);
    if (u.href === 'https://api.replicate.com/v1/files' && init.method === 'POST') { files++; return json(201, { id: 'ZmlsZQ' + files + '.png', urls: { get: 'https://api.replicate.com/v1/files/ZmlsZQ' + files + '.png' } }); }
    const m = /^\/v1\/predictions\/([a-z0-9]+)$/.exec(u.pathname);
    if (u.origin === 'https://api.replicate.com' && m) return json(200, { id: m[1], ...prediction(m[1]) });
    if (read && u.origin === 'https://storage.test') return new Response(await read(u.pathname.slice(1)), { status: 200, headers: { 'content-type': 'image/png' } });
    throw Error('unexpected network call ' + (init.method || 'GET') + ' ' + u.href);
  };
  return { fetchImpl, calls, posts: () => calls.filter(c => c.url === PREDICT) };
}

// Live run 2026-11-11: every prediction sent with grounding off failed at Replicate (RefreshError invalid_grant) and every grounded one
// succeeded, so both groundings are ON for every call (Nik 2026-10-31); only an explicit search: false turns them off.
test('nanoBananaInput: the schema names, both groundings ON by default for every route, off only when params.search is false', () => {
  const input = nanoBananaInput({ model: 'nano_banana_2_1', prompt: 'A lighthouse.', aspect_ratio: '16:9', resolution: '1k', thinking_level: 'high' });
  assert.deepEqual(input, { prompt: 'A lighthouse.', aspect_ratio: '16:9', resolution: '1K', google_search: true, image_search: true, output_format: 'png' });
  const withInputs = nanoBananaInput({ prompt: 'Edit image 1.', resolution: '2k' }, ['https://api.replicate.com/v1/files/a', 'https://api.replicate.com/v1/files/b']);
  assert.deepEqual([withInputs.image_input.length, withInputs.aspect_ratio, withInputs.resolution, withInputs.google_search, withInputs.image_search], [2, 'match_input_image', '2K', true, true]);
  const off = nanoBananaInput({ prompt: 'A lamp.', search: false });
  assert.deepEqual([off.google_search, off.image_search], [false, false]);
  assert.throws(() => nanoBananaInput({ prompt: 'x', aspect_ratio: '7:3' }), /aspect_ratio_unsupported/);
  assert.throws(() => nanoBananaInput({ prompt: 'x', resolution: '8k' }), /resolution_unsupported/);
  assert.throws(() => nanoBananaInput({ prompt: ' ' }), /prompt_required/);
});

test('route resolutions on Replicate (Nik 2026-10-31): character sheets 2K, locations 1K, board frames 1K, every other image 1K', () => {
  const resolutionOf = route => nanoBananaInput({ ...providerArguments(route).arguments.params, prompt: 'x' }).resolution;
  for (const route of ['cast_turnaround', 'identity_variant', 'cast_state', 'person_age', 'wardrobe', 'condition']) assert.equal(resolutionOf(route), '2K', route);
  for (const route of ['location_draft', 'location_icon', 'location_final', 'location_state', 'sublocation']) assert.equal(resolutionOf(route), '1K', route);
  for (const route of ['prop_base', 'style_transfer', 'studio_image', 'cast_edit', 'tour', 'place_landmark', 'comic_page', 'frame_edit', 'board_frame']) assert.equal(resolutionOf(route), '1K', route);
  for (const [name, r] of Object.entries(ROUTES).filter(([, r]) => r.tool === 'generate_image')) assert.ok(['1k', '2k'].includes(r.args.resolution), name);
});

test('replicateImages: null without the token; one prediction per submit on google/nano-banana-2.1, polled read-only', async () => {
  assert.equal(replicateImages({}), null);
  const logs = [];
  const mock = replicateFetch();
  const r = replicateImages({ REPLICATE_API_TOKEN: TOKEN }, mock.fetchImpl, e => logs.push(e));
  const receipt = await r.submit({ model: 'nano_banana_2_1', prompt: 'A lighthouse.', aspect_ratio: '16:9', resolution: '1k', medias: [{ role: 'image_references', value: 'f1' }] });
  const [post] = mock.posts();
  assert.equal(post.headers.Authorization, 'Bearer ' + TOKEN);
  assert.deepEqual(post.body.input, { prompt: 'A lighthouse.', image_input: ['https://api.replicate.com/v1/files/f1'], aspect_ratio: '16:9', resolution: '1K', google_search: true, image_search: true, output_format: 'png' });
  assert.deepEqual(receipt.structuredContent, { job_id: 'pred0abc123xyz', provider: 'replicate', model: REPLICATE_NANO_MODEL, status: 'starting' });
  // The log shows the request's settings, never the token or the prompt text.
  const sent = logs.find(l => l.event === 'replicate_image_submit');
  assert.deepEqual([sent.input.resolution, sent.input.google_search, sent.input.image_search, sent.input.image_input], ['1K', true, true, 1]);
  assert.ok(!JSON.stringify(logs).includes(TOKEN) && !JSON.stringify(logs).includes('A lighthouse.'));

  await assert.rejects(r.submit({ prompt: 'x', medias: [{ role: 'image_references', value: 'https://elsewhere.test/a.png' }] }), /input_unavailable/);
  const refused = await replicateImages({ REPLICATE_API_TOKEN: TOKEN }, replicateFetch({ create: () => json(422, { detail: 'bad input' }) }).fetchImpl).submit({ prompt: 'x' });
  assert.equal(refused.isError, true);
  await assert.rejects(replicateImages({ REPLICATE_API_TOKEN: TOKEN }, replicateFetch({ create: () => json(503, {}) }).fetchImpl).submit({ prompt: 'x' }), /replicate_unavailable/);

  assert.deepEqual(predictionStatus('p1', { status: 'succeeded', output: 'https://replicate.delivery/xezq/out.png', metrics: { predict_time: 9.1 } }),
    { job_id: 'p1', state: 'done', urls: ['https://replicate.delivery/xezq/out.png'], status: 'succeeded', metrics: { predict_time: 9.1 } });
  assert.equal(predictionStatus('p1', { status: 'failed', error: 'E005' }).state, 'failed');
  assert.equal(predictionStatus('p1', { status: 'starting' }).state, 'running');
  assert.equal(viaReplicate({ replicate: r }, { dispatch: 'replicate' }), true);
  assert.equal(viaReplicate({ replicate: r }, {}), false);
  assert.throws(() => viaReplicate({ replicate: null }, { dispatch: 'replicate' }), /replicate_not_configured/);
});

// The whole storyboard path through the real app, SQL, queue and compositors on the Morpheus Wallet: its inputs, its one submission and
// its polling go to Replicate.
test('storyboard wave on the Morpheus Wallet: inputs to Replicate files, one grounded nano-banana-2.1 prediction at 1K, no flare call (mocked, no spend)', async t => {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const tokenKey = randomBytes(32).toString('base64');
  const platformToken = randomBytes(24).toString('base64url');
  const higgsfieldCalls = [];
  const platform = higgsfieldPlatform({ key: 'id:secret', base: 'https://api.higgsfield.test', media: memoryMediaStore(), sleep: async () => {},
    fetchImpl: async url => { higgsfieldCalls.push(String(url)); throw Error('no Higgsfield call expected'); }, readInput: async () => { throw Error('no import expected'); } });
  const app = express();
  app.all('/mcp', express.json({ limit: '1mb' }), platformMcpHandler({ token: platformToken, platform, version: 'test' }));
  const server = app.listen(0, '127.0.0.1'); await new Promise(r => server.on('listening', r)); t.after(() => new Promise(r => server.close(r)));
  const url = 'http://127.0.0.1:' + server.address().port + '/mcp';

  let s, state = 'processing';
  const mock = replicateFetch({ read: async path => s.repo.download(path),
    prediction: () => (state === 'succeeded' ? { status: 'succeeded', output: 'https://replicate.delivery/xezq/board.png', metrics: { predict_time: 12.5 } } : { status: state }) });
  const noise = Buffer.alloc(2016 * 1134 * 3);
  for (let i = 0; i < noise.length; i++) noise[i] = (i * 7919) % 251;
  const grid = await sharp(noise, { raw: { width: 2016, height: 1134, channels: 3 } }).png().toBuffer();
  const fetched = [];
  s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' },
    env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token, PROVIDER_TOKEN_KEY: tokenKey, PROVIDER_DISPATCH_ENABLED: 'true' },
    replicate: replicateImages({ REPLICATE_API_TOKEN: TOKEN }, mock.fetchImpl),
    discover: async () => ({ resource: url, issuer: PLATFORM_AS, as: {} }),
    fetchOutput: async (provider, out, o) => { fetched.push([provider, out]); return { bytes: grid, ...verifyOutput(grid, 'image/png', o.expectedKind), source_host: new URL(out).hostname }; } });
  t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  await s.db.query("select public.mwcp_provider('conn_put',$1::jsonb)", [JSON.stringify({ owner: users[0], provider: 'higgsfield', authorization_server: PLATFORM_AS, client_id: 'dev-local',
    access_enc: sealer(tokenKey).seal(platformToken), scope: 'openid email offline_access' })]);
  const ok = r => { assert.equal(r.isError, undefined, r.content?.[0]?.text); return r._meta?.['mw/payload'] ?? r._meta?.['mw/execution'] ?? r.structuredContent; };
  const call = (name, args) => s.call(name, args, { client: 'chatgpt' });

  const WS = 'workspace_trailer', tps = [1, 2, 3].map(n => 'time_point_000' + n);
  sa.state.required.set(users[0] + ':' + PROJECT + ':' + WS, [{ node: tps[0], slot: 'storyboard', kind: 'board', time_point: tps[0], time_points: tps }]);
  const req = ok(await call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'storyboards', idempotency_key: 'replicate-wave-01' }));
  await s.db.query('select public.mwcp_wave_approve($1,$2,$3,$4)', [users[0], req.wave_id, req.manifest_hash, req.version]);
  const put = async (w, h, color) => {
    const bytes = await sharp({ create: { width: w, height: h, channels: 3, background: color } }).png().toBuffer();
    const m = await media(s.db, 'reserve_media_upload', { project_id: PROJECT, filename: 'in.png', mime_type: 'image/png', size: bytes.length, idempotency_key: 'put-' + randomBytes(6).toString('hex') });
    await s.repo.store(m.object_path, bytes, 'image/png');
    await media(s.db, 'finalize_media_upload', { project_id: PROJECT, media_id: m.media_id, idempotency_key: 'fin-' + randomBytes(6).toString('hex') });
    return m.media_id;
  };
  // The location pictures are linked where the frame prepare reads them (its top-down and its icon).
  const topdown = await put(2048, 1152, '#ccc'), icon = await put(1024, 1024, '#999');
  await media(s.db, 'node_link', { project_id: PROJECT, media_id: topdown, node: 'location_lighthouse', role: 'reference', slot: 'location_topdown', workspace_id: WS, idempotency_key: 'replicate-loc-top' });
  await media(s.db, 'node_link', { project_id: PROJECT, media_id: icon, node: 'location_lighthouse', role: 'icon', slot: 'location_icon', workspace_id: WS, idempotency_key: 'replicate-loc-icon' });
  // The board as Story Atom reads it, under every time point key (its board_inputs answers by time point).
  const boardObj = { node: tps[0], style_line: 'Ink and watercolour, storm light.', cast: [], props: [],
    location: { node: 'location_lighthouse', name: 'Lighthouse' },
    time_points: tps.map(time_point => ({ time_point, source: 'The keeper climbs.', action: 'The keeper climbs.', dialogue: [] })) };
  sa.state.boards = new Map(tps.map(tp => [tp, boardObj]));
  const item = req.items[0];
  // Owner ruling 2026-11-11: Replicate is the Morpheus Wallet's engine; with provider higgsfield the same frame runs on Higgsfield (higgsfield-dispatch.test.js).
  const job = ok(await call('prepare_wave_item', { project_id: PROJECT, wave_id: req.wave_id, item: item.key, provider: 'morpheus_wallet', idempotency_key: 'replicate-frame-01' }));
  assert.equal(job.state, 'approved');
  assert.deepEqual(job.dispatched_on, { engine: 'replicate', model: 'google/nano-banana-2.1', account: 'morpheus_wallet' });
  assert.equal((await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: job.job_id })).spec.dispatch, 'replicate', 'frozen for Replicate at prepare');
  assert.equal(mock.calls.length, 0, 'preparing reaches no provider');

  await s.app.locals.queue.tick();
  assert.equal(mock.calls.filter(c => c.url === 'https://api.replicate.com/v1/files').length, 1, 'the one frame input (its location sheet) goes to Replicate files');
  const posts = mock.posts();
  assert.equal(posts.length, 1, 'one paid request');
  const { prompt, ...input } = posts[0].body.input;
  assert.match(prompt, /keeper climbs/);
  // final_prompt (owner steer): the prepared job, a fresh read, the wave and the event feed all show the exact string sent to Replicate.
  assert.equal(job.final_prompt, prompt, 'prepare_wave_item result');
  assert.equal(ok(await call('read_provider_job', { project_id: PROJECT, job_id: job.job_id })).final_prompt, prompt, 'read_provider_job');
  const waveRead = ok(await call('read_wave', { project_id: PROJECT, wave_id: req.wave_id }));
  assert.equal(waveRead.jobs[0].final_prompt, prompt, 'read_wave job');
  assert.equal(waveRead.items.find(i => i.key === item.key).final_prompt, prompt, 'read_wave item');
  const feed = ok(await call('get_execution_updates', { project_id: PROJECT, after_seq: 0, limit: 50 }));
  assert.ok(feed.events.length && feed.events.every(e => e.final_prompt === prompt), 'get_execution_updates events');
  assert.deepEqual(input, { image_input: ['https://api.replicate.com/v1/files/ZmlsZQ1.png'], aspect_ratio: '16:9', resolution: '1K',
    google_search: true, image_search: true, output_format: 'png' });
  assert.deepEqual(higgsfieldCalls, [], 'nothing reached Higgsfield');
  assert.ok(!mock.calls.some(c => c.url.includes(FLARE_ENDPOINT)));
  assert.equal((await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: job.job_id })).state, 'response_received');

  await s.app.locals.queue.tick();
  assert.equal(fetched.length, 0, 'still processing: nothing stored');
  state = 'succeeded';
  await s.app.locals.queue.tick();
  assert.deepEqual(fetched, [['higgsfield', 'https://replicate.delivery/xezq/board.png']]);
  const done = await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: job.job_id });
  assert.equal(done.state, 'ingested');
  assert.equal(done.outputs[0].provider_job_id, 'native:pred0abc123xyz', 'a Wallet job id is never offered to a person\'s provider');
  assert.equal((await media(s.db, 'node_links', { project_id: PROJECT, node: tps[0] })).links.filter(l => l.role === 'frame').length, 1, 'the frame lands on its own time point');
  for (const tp of tps.slice(1)) assert.equal((await media(s.db, 'node_links', { project_id: PROJECT, node: tp })).links.filter(l => l.role === 'frame').length, 0, tp + ': nothing is stored for an unprepared time point');
  assert.equal(mock.posts().length, 1, 'never resubmitted');
});
