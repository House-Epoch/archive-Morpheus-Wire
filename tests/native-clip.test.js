import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { users, PROJECT, readyMedia } from './helpers.js';
import { stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { loadConfig } from '../src/core/config.js';
import { ROUTES, ROUTES_NOT_READY, SEEDANCE, tablePrice, clipResolutionOf, setClipResolution, routeNotReady, routeNotReadyReason, assertRouteReady } from '../src/core/execution/routes.js';
import { nativeHiggsfield, SEEDANCE_ENDPOINT } from '../src/core/execution/native-higgsfield.js';
import { verifyOutput } from '../src/core/execution/provider-output.js';
import { sealer } from '../src/core/providers.js';

// W13: the clip route is ready exactly when the native video key (HIGGSFIELD_API_KEY) is set. Every network call here is a stub: nothing is spent.
const WS = 'workspace_trailer', REQ = '11111111-2222-4333-8444-555555555555', KEY = 'id:secret-value';
const svc = { role: 'mcp', defaultOrigin: 'https://plugin.test' };
const cfg = env => loadConfig({ PUBLIC_ORIGIN: 'https://plugin.test', ...env }, svc);
const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const mp4 = () => { const b = Buffer.alloc(64); b.write('\0\0\0\x18ftypisom', 0, 'latin1'); return b; };

test('readiness: clip follows the native video key; clip_extend stays not ready; the env list still overrides', () => {
  assert.ok(!ROUTES_NOT_READY.has('clip') && ROUTES_NOT_READY.has('clip_extend'));
  assert.equal(cfg({ HIGGSFIELD_API_KEY: KEY }).routesNotReady, ROUTES_NOT_READY, 'key set: the default list, clip ready');
  const without = cfg({}).routesNotReady;
  assert.ok(without.has('clip') && without.has('clip_extend'), 'no key: clip is not ready');
  assert.ok(!ROUTES_NOT_READY.has('clip'), 'the shared default is never mutated');
  assert.equal(cfg({ ROUTES_NOT_READY: '' }).routesNotReady.size, 0, 'the env override wins over the key rule');
  assert.deepEqual([...cfg({ ROUTES_NOT_READY: 'clip', HIGGSFIELD_API_KEY: KEY }).routesNotReady], ['clip']);
  assert.throws(() => assertRouteReady({ config: { routesNotReady: without } }, 'clip'), err => err.message === 'route_not_ready' && err.details.reason === routeNotReadyReason('clip') && err.details.route === 'clip' && err.details.missing === 'native_video_key');
  assert.doesNotThrow(() => assertRouteReady({ config: cfg({ HIGGSFIELD_API_KEY: KEY }) }, 'clip'));
  assert.equal(routeNotReady('comic_page').details.missing, undefined);
});

test('pricing: a native clip is priced per second at the 480p Seedance rate (3 credits a second)', () => {
  // The table prices the 480p rate only; the 720p default has no table price (cost not known, never refused).
  const before = clipResolutionOf();
  try {
    setClipResolution('480p');
    const args = { model: ROUTES.clip.model, ...ROUTES.clip.args };
    assert.equal(ROUTES.clip.model, SEEDANCE);
    assert.deepEqual([tablePrice(args, 8), tablePrice(args, 30), tablePrice(args, null)], [24, 90, null]);
  } finally { setClipResolution(before); }
  assert.equal(tablePrice({ model: ROUTES.clip.model, ...ROUTES.clip.args }, 8), null);
});

function platform() {
  const calls = [];
  let status = { status: 'queued' };
  const fetchImpl = async (url, init = {}) => {
    const u = new URL(url);
    calls.push({ method: init.method || 'GET', host: u.hostname, path: u.pathname.slice(1), headers: init.headers || {}, body: typeof init.body === 'string' ? JSON.parse(init.body) : init.body });
    if (u.pathname === '/files/generate-upload-url') return json(200, { upload_url: 'https://upload.test/put', public_url: 'https://cdn.test/in' + calls.length + '.png' });
    if (u.hostname === 'upload.test') return new Response('', { status: 200 });
    if (u.hostname !== 'api.higgsfield.ai') return new Response(await sharp({ create: { width: 64, height: 64, channels: 3, background: '#888' } }).png().toBuffer(), { status: 200, headers: { 'content-type': 'image/png' } });
    if (u.pathname === '/' + SEEDANCE_ENDPOINT) return json(200, { request_id: REQ, status: 'queued' });
    if (u.pathname === '/requests/' + REQ + '/status') return json(200, status);
    throw Error('unexpected ' + init.method + ' ' + u.href);
  };
  return { fetchImpl, calls, setStatus: s => { status = s; } };
}

test('payload shape: the images, the per-board prompt, duration and aspect go to the Seedance endpoint with Key auth; the key is not in the result', async () => {
  const p = platform();
  const session = nativeHiggsfield({ HIGGSFIELD_API_KEY: KEY }, p.fetchImpl).session();
  const first = JSON.parse((await session.call('media_import_url', { url: 'https://storage.test/board.png', type: 'image' })).content[0].text);
  const sent = await session.call('generate_video', { params: { model: 'seedance_2_5', prompt: '[Image1] is the Director Board. 0-8s: Mara runs.', duration: 24, aspect_ratio: '21:9',
    medias: [{ role: 'image_references', value: first.media_id }] } });
  const post = p.calls.find(c => c.path === SEEDANCE_ENDPOINT);
  assert.equal(post.method, 'POST');
  assert.equal(post.headers.Authorization, 'Key ' + KEY);
  assert.ok(post.headers['Idempotency-Key']);
  assert.deepEqual(post.body, { prompt: '[Image1] is the Director Board. 0-8s: Mara runs.', duration: 24, resolution: '480p', aspect_ratio: '21:9', bitrate_mode: 'standard', generate_audio: true,
    image_urls: ['https://cdn.test/in2.png'] });
  assert.deepEqual(JSON.parse(sent.content[0].text), { job_id: REQ, status: 'queued' });
  await session.call('generate_video', { params: { model: 'seedance_2_5', prompt: 'Portrait trailer board.', duration: 20, aspect_ratio: '9:16', medias: [{ role: 'image_references', value: first.media_id }] } });
  const portrait = p.calls.filter(c => c.path === SEEDANCE_ENDPOINT).at(-1);
  assert.deepEqual([portrait.body.duration, portrait.body.resolution, portrait.body.aspect_ratio, portrait.body.bitrate_mode, portrait.body.generate_audio, portrait.body.image_urls],
    [20, '480p', '9:16', 'standard', true, ['https://cdn.test/in2.png']]);
  assert.equal(tablePrice({ model: ROUTES.clip.model, mode: 'omni_reference', resolution: '480p' }, 20), 60, '20 seconds at 480p retains the native three-credit-per-second estimate');
  assert.ok(!JSON.stringify(sent).includes(KEY));
  await session.call('generate_video', { params: { model: 'seedance_2_5', prompt: 'HD master clip.', duration: 8, aspect_ratio: '16:9', resolution: '1080p', bitrate_mode: 'high', medias: [{ role: 'image_references', value: first.media_id }] } });
  const hdPost = p.calls.filter(c => c.path === SEEDANCE_ENDPOINT).at(-1);
  assert.equal(hdPost.body.resolution, '1080p');
  assert.equal(hdPost.body.bitrate_mode, 'high');
  // Errors map: 4xx is a coded refusal (nothing was charged), 5xx is an unknown outcome that throws.
  const refuse = nativeHiggsfield({ HIGGSFIELD_API_KEY: KEY }, async (url, init) => (String(url).includes('/files/') ? p.fetchImpl(url, init) : String(url).startsWith('https://api') ? json(402, { detail: 'no credits' }) : p.fetchImpl(url, init))).session();
  const imp = JSON.parse((await refuse.call('media_import_url', { url: 'https://storage.test/b.png' })).content[0].text);
  const r402 = await refuse.call('generate_video', { params: { model: 'm', prompt: 'x', medias: [{ role: 'image_references', value: imp.media_id }] } });
  assert.deepEqual([r402.isError, JSON.parse(r402.content[0].text).error], [true, 'higgsfield_402']);
});

test('status polling: queued and in_progress are running, completed returns the result URL, failed and nsfw are terminal, an unreadable status is never a failure', async () => {
  const p = platform();
  const session = nativeHiggsfield({ HIGGSFIELD_API_KEY: KEY }, p.fetchImpl, () => {}, { sleep: async () => {} }).session();
  const wait = async () => JSON.parse((await session.call('jobs_wait', { jobs: [{ index: 0, job_id: REQ }], timeout_seconds: 0 })).content[0].text);
  p.setStatus({ status: 'queued' });
  assert.deepEqual([(await wait()).jobs[0].status, (await wait()).all_terminal], ['queued', false]);
  p.setStatus({ status: 'completed', video: { url: 'https://cdn.higgsfield.ai/out/clip.mp4' } });
  const done = await wait();
  assert.deepEqual([done.jobs[0].status, done.jobs[0].results, done.all_terminal], ['completed', [{ url: 'https://cdn.higgsfield.ai/out/clip.mp4' }], true]);
  for (const st of ['failed', 'nsfw']) { p.setStatus({ status: st }); assert.deepEqual([(await wait()).jobs[0].status, (await wait()).all_terminal], [st, true]); }
  const down = nativeHiggsfield({ HIGGSFIELD_API_KEY: KEY }, async () => { throw Error('network'); }).session();
  assert.equal(JSON.parse((await down.call('jobs_wait', { jobs: [{ index: 0, job_id: REQ }] })).content[0].text).jobs[0].status, 'unknown');
});

test('a native clip end to end with a stubbed Higgsfield: prepare (final_prompt), approve, submit once, poll, ingest, link', async t => {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const p = platform();
  const env = { HIGGSFIELD_API_KEY: KEY };
  const s = await stack({ env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token, ROUTES_NOT_READY: undefined, PROVIDER_DISPATCH_ENABLED: 'true', ...env },
    higgsfield: nativeHiggsfield(env, p.fetchImpl, () => {}, { sleep: async () => {} }),
    fetchOutput: async (provider, url, o) => { const bytes = mp4(); return { bytes, ...verifyOutput(bytes, null, o.expectedKind), source_host: new URL(url).hostname }; },
    waveFor: wave => async (owner, action, q) => (action === 'storyboard_read' ? { board: q.board, approved: true } : wave(owner, action, q)) });
  t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  const board = await readyMedia(s.db);
  assert.ok(!s.app.locals.config?.routesNotReady?.has('clip'), 'the clip route is ready with the key');
  const prompt = '[Image1] is the Director Board. 0-8s: Mara runs.';
  const prepared = await s.call('prepare_provider_job', { project_id: PROJECT, workspace_id: WS, route: 'clip', node: 'board_0001', tool: 'generate_video', prompt,
    arguments: { params: { model: 'seedance_2_5', mode: 'omni_reference', resolution: '480p', bitrate_mode: 'standard', generate_audio: true, duration: 16 } }, inputs: [{ role: 'image_references', media_id: board.media_id }],
    association: { role: 'clip', targets: [{ node: 'time_point_0001', time_point: 'time_point_0001' }], workspace_id: WS }, output_key: WS + ':board_0001_clip', idempotency_key: 'native-clip-0001' }, { client: 'chatgpt' });
  assert.equal(prepared.isError, undefined, prepared.content?.[0]?.text);
  const job = JSON.parse(prepared.content[0].text.slice(prepared.content[0].text.indexOf("{"), prepared.content[0].text.lastIndexOf("}") + 1)); // the job view the agent reads, final_prompt first
  assert.equal(job.final_prompt, prompt, 'prepare shows the exact Seedance prompt');
  assert.equal(job.native.engine, 'higgsfield');
  assert.equal(job.usage.estimate.credits, 48, '16 s at 3 credits a second');
  assert.equal(p.calls.filter(c => c.path === SEEDANCE_ENDPOINT).length, 0, 'preparing spends nothing');
  const approve = await fetch(s.url + '/internal/approve', { method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + sa.token, 'x-user-id': users[0] },
    body: JSON.stringify(sa.press(users[0], 'approve', { project_id: PROJECT, workspace_id: WS, job_id: job.job_id, manifest_hash: job.manifest_hash, expected_version: job.version })) });
  assert.equal(approve.status, 200);
  const queue = s.app.locals.queue, read = () => s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: job.job_id });
  await queue.tick();
  const posts = p.calls.filter(c => c.path === SEEDANCE_ENDPOINT);
  assert.equal(posts.length, 1, 'one paid request');
  assert.deepEqual([posts[0].body.prompt, posts[0].body.duration, posts[0].body.aspect_ratio, posts[0].body.image_urls.length], [prompt, 16, '16:9', 1]);
  assert.equal((await read()).state, 'response_received');
  p.setStatus({ status: 'in_progress' });
  await queue.tick();
  assert.equal((await read()).state, 'response_received', 'still running: not ingested, not failed');
  p.setStatus({ status: 'completed', video: { url: 'https://cdn.higgsfield.ai/out/clip.mp4' } });
  await queue.tick();
  assert.equal((await read()).state, 'ingested');
  assert.equal(p.calls.filter(c => c.path === SEEDANCE_ENDPOINT).length, 1, 'polling never resubmits');
  const links = await s.repo.media(users[0], 'node_links', { project_id: PROJECT, node: 'time_point_0001' });
  assert.equal(links.links.length, 1, 'the clip is linked to its time point');
});

test('without the key the clip is refused at the door with route_not_ready and nothing is stored', async t => {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token, ROUTES_NOT_READY: undefined, PROVIDER_DISPATCH_ENABLED: 'true' },
    waveFor: wave => async (owner, action, q) => (action === 'storyboard_read' ? { board: q.board, approved: true } : wave(owner, action, q)) });
  t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  const r = await s.call('prepare_provider_job', { project_id: PROJECT, workspace_id: WS, route: 'clip', node: 'board_0001', tool: 'generate_video', prompt: 'x', idempotency_key: 'native-clip-0002' }, { client: 'chatgpt' });
  assert.equal(r.structuredContent.code, 'route_not_ready');
  assert.equal((await s.db.query('select count(*)::int n from public.mwcp_execution_jobs')).rows[0].n, 0);
});

test('a prompt over the Seedance limit is cut at dispatch with a warning on the receipt and in the job view, never silently', async () => {
  const { jobView } = await import('../src/core/execution/jobs.js');
  const { SEEDANCE_PROMPT_MAX } = await import('../src/core/execution/native-higgsfield.js');
  const p = platform();
  const logs = [];
  const session = nativeHiggsfield({ HIGGSFIELD_API_KEY: KEY }, p.fetchImpl, e => logs.push(e)).session();
  const first = JSON.parse((await session.call('media_import_url', { url: 'https://storage.test/board.png', type: 'image' })).content[0].text);
  const long = 'Noir. ' + 'x'.repeat(SEEDANCE_PROMPT_MAX + 100);
  const sent = await session.call('generate_video', { params: { model: 'seedance_2_5', prompt: long, duration: 8, aspect_ratio: '16:9', medias: [{ role: 'image_references', value: first.media_id }] } });
  const post = p.calls.filter(c => c.path === SEEDANCE_ENDPOINT).at(-1);
  assert.equal(post.body.prompt.length, SEEDANCE_PROMPT_MAX);
  const receipt = JSON.parse(sent.content[0].text);
  assert.deepEqual(receipt.warnings, [{ code: 'prompt_truncated', from: long.length, to: SEEDANCE_PROMPT_MAX }]);
  assert.ok(logs.some(l => l.event === 'native_higgsfield_prompt_truncated'));
  const view = jobView({ job_id: 'job_x', project_id: 'project_x', version: 1, state: 'response_received', response: sent, spec: { provider: 'higgsfield', route: 'clip', tool: 'generate_video', arguments: { params: { prompt: long } } } });
  assert.deepEqual(view.dispatch_warnings, receipt.warnings);
  // A prompt within the limit carries no warning.
  const short = await session.call('generate_video', { params: { model: 'seedance_2_5', prompt: 'Short.', duration: 8, aspect_ratio: '16:9', medias: [{ role: 'image_references', value: first.media_id }] } });
  assert.equal(JSON.parse(short.content[0].text).warnings, undefined);
});
