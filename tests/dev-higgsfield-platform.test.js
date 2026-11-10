import test from 'node:test';
import assert from 'node:assert/strict';
import { randomBytes, randomUUID } from 'node:crypto';
import express from 'express';
import sharp from 'sharp';
import { media, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { sealer } from '../src/core/providers.js';
import { withProviderSession } from '../src/core/execution/provider-session.js';
import { verifyOutput } from '../src/core/execution/provider-output.js';
import { FLARE_ENDPOINT, SEEDANCE_ENDPOINT, PLATFORM_AS, PLATFORM_TOOLS, higgsfieldPlatform, memoryMediaStore, platformMcpHandler } from '../scripts/dev-higgsfield-platform.mjs';

// The dev-only Higgsfield platform path (scripts/dev-higgsfield-platform.mjs, served by scripts/dev-local.mjs). Every
// Higgsfield HTTP call goes to a mocked fetch: nothing here reaches the network and nothing is spent.
const KEY = 'test-key-id:test-key-secret';
const BASE = 'https://api.higgsfield.test';
const WS = 'workspace_trailer';
const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const payload = r => JSON.parse(r.content[0].text);

// A mocked Higgsfield platform: upload URLs, presigned PUTs, flare submissions and request status. Anything else fails the test.
function platformFetch({ submit = () => json(200, { request_id: randomUUID(), status: 'queued' }), statusOf = () => ({ status: 'in_progress' }) } = {}) {
  const calls = [];
  let uploads = 0;
  const fetchImpl = async (url, init = {}) => {
    const u = new URL(url), headers = Object.fromEntries(Object.entries(init.headers || {}).map(([k, v]) => [k.toLowerCase(), v]));
    const body = init.body && typeof init.body === 'string' ? JSON.parse(init.body) : init.body;
    calls.push({ method: init.method || 'GET', url: u.href, path: u.pathname, headers, body });
    if (u.origin === BASE && u.pathname === '/files/generate-upload-url' && init.method === 'POST') {
      uploads++;
      return json(200, { public_url: 'https://cdn.higgsfield.test/uploads/' + uploads + '.png', upload_url: 'https://s3.higgsfield.test/put/' + uploads + '?X-Amz-Signature=abc',
        content_type: body.content_type, upload_headers: { 'Content-Type': body.content_type, 'x-amz-tagging': 'retention=1d' } });
    }
    if (u.origin === 'https://s3.higgsfield.test' && init.method === 'PUT') return new Response(null, { status: 200 });
    if (u.origin === BASE && (u.pathname === '/' + FLARE_ENDPOINT || u.pathname === '/' + SEEDANCE_ENDPOINT) && init.method === 'POST') return submit(body);
    const m = /^\/requests\/([0-9a-f-]{36})\/status$/.exec(u.pathname);
    if (u.origin === BASE && m) { const s = statusOf(m[1]); return s instanceof Response ? s : json(200, { request_id: m[1], ...s }); }
    throw Error('unexpected network call ' + (init.method || 'GET') + ' ' + u.href);
  };
  return { fetchImpl, calls, count: path => calls.filter(c => c.path === path).length };
}
const png = () => sharp({ create: { width: 8, height: 8, channels: 3, background: '#123' } }).png().toBuffer();
const adapter = async (mock, extra = {}) => {
  const logs = [];
  const bytes = await png();
  const p = higgsfieldPlatform({ key: KEY, base: BASE, fetchImpl: mock.fetchImpl, media: memoryMediaStore(), log: e => logs.push(e), sleep: async () => {},
    readInput: async url => { if (!url.startsWith('http://localhost:3217/dev-storage/')) throw Error('not_dev_storage'); return { bytes, mime: 'image/png' }; }, ...extra });
  return { p, logs, bytes };
};

test('platform adapter: import uploads through a presigned URL (no key on the PUT); generate_image maps to one flare call', async () => {
  const id = randomUUID();
  const mock = platformFetch({ submit: () => json(200, { request_id: id, status: 'queued' }) });
  const { p, logs, bytes } = await adapter(mock);
  assert.deepEqual(p.tools.map(t => t.name), ['generate_image', 'media_import_url', 'jobs_wait', 'generate_video'], 'image tools plus Seedance via Higgsfield (no Replicate key needed); audio is refused at prepare');

  const imported = payload(await p.call('media_import_url', { url: 'http://localhost:3217/dev-storage/project_x/media_1/sheet.png', type: 'image' }));
  assert.match(imported.media_id, /^hfp_[0-9a-f]{32}$/);
  const [made, put] = mock.calls;
  assert.deepEqual([made.method, made.path, made.headers.authorization, made.body], ['POST', '/files/generate-upload-url', 'Key ' + KEY, { content_type: 'image/png' }]);
  assert.deepEqual([put.method, put.headers.authorization, put.headers['x-amz-tagging'], put.headers['content-type']], ['PUT', undefined, 'retention=1d', 'image/png']);
  assert.ok(Buffer.from(put.body).equals(bytes), 'the stored bytes are uploaded unchanged');

  const r = payload(await p.call('generate_image', { params: { model: 'nano_banana_2_1', prompt: 'Noir. Six panels.', aspect_ratio: '21:9', resolution: '4k',
    medias: [{ role: 'image_references', value: imported.media_id }] } }));
  assert.deepEqual(r, { job_id: id, status: 'queued' }, 'the request id is the receipt job id Morpheus records');
  const flare = mock.calls.filter(c => c.path === '/' + FLARE_ENDPOINT);
  assert.equal(flare.length, 1);
  assert.deepEqual(flare[0].body, { prompt: 'Noir. Six panels.', aspect_ratio: '21:9', resolution: '2k', quality: 'high', image_urls: ['https://cdn.higgsfield.test/uploads/1.png'] });
  assert.equal(flare[0].headers.authorization, 'Key ' + KEY);
  assert.match(flare[0].headers['idempotency-key'], /^[0-9a-f-]{36}$/);
  assert.ok(logs.some(l => l.event === 'dev_hf_platform_submit' && l.route_model === 'nano_banana_2_1' && l.substituted === true));
  assert.ok(!JSON.stringify(logs).includes('test-key-secret'), 'the key is never logged');
});

test('platform adapter: definite refusals spend nothing; an unknown submit outcome is thrown, never turned into a failure', async () => {
  const mock = platformFetch();
  const { p } = await adapter(mock);
  const refusedCode = r => { assert.equal(r.isError, true); return payload(r).error; };
  assert.equal(refusedCode(await p.call('generate_image', { params: { model: 'nano_banana_2_1', prompt: 'x', aspect_ratio: '5:4' } })), 'aspect_ratio_unsupported');
  assert.equal(refusedCode(await p.call('generate_image', { params: { model: 'nano_banana_2_1', prompt: 'x', aspect_ratio: '16:9', medias: [{ role: 'image_references', value: 'hfp_' + 'a'.repeat(32) }] } })), 'input_unavailable');
  assert.equal(refusedCode(await p.call('generate_image', { params: { model: 'nano_banana_2_1', aspect_ratio: '16:9' } })), 'prompt_required');
  assert.equal(refusedCode(await p.call('media_import_url', { url: 'https://evil.test/x.png', type: 'image' })), 'import_source_invalid');
  assert.equal(refusedCode(await p.call('generate_audio', { params: { model: 'text2speech_v2', prompt: 'x' } })), 'unknown_tool');
  assert.equal(mock.calls.length, 0, 'nothing reached Higgsfield');

  const paid = platformFetch({ submit: () => json(402, { detail: 'Not enough credits' }) });
  assert.equal(refusedCode(await (await adapter(paid)).p.call('generate_image', { params: { model: 'gpt_image_2_5', prompt: 'x', aspect_ratio: '2:3' } })), 'higgsfield_402');
  const down = platformFetch({ submit: () => json(503, {}) });
  await assert.rejects((await adapter(down)).p.call('generate_image', { params: { model: 'gpt_image_2_5', prompt: 'x', aspect_ratio: '2:3' } }), /higgsfield_unavailable/);
  const lost = platformFetch({ submit: () => { throw Error('socket hang up'); } });
  await assert.rejects((await adapter(lost)).p.call('generate_image', { params: { model: 'gpt_image_2_5', prompt: 'x', aspect_ratio: '2:3' } }), /socket hang up/);
  assert.throws(() => higgsfieldPlatform({ key: KEY, quality: 'ultra' }), /DEV_HF_FLARE_QUALITY/);
});

test('platform adapter: jobs_wait reads request status (free); an unreadable status stays running; a prior request id is an input', async () => {
  const done = randomUUID(), running = randomUUID(), blocked = randomUUID(), unread = randomUUID();
  const statuses = { [done]: { status: 'completed', images: [{ url: 'https://d8j0ntlcm91z4.cloudfront.net/out/1.png' }] }, [running]: { status: 'in_progress' }, [blocked]: { status: 'nsfw' } };
  const mock = platformFetch({ statusOf: id => statuses[id] ?? json(500, {}) });
  const hosts = [];
  const { p, logs } = await adapter(mock, { outputHostAllowed: h => { hosts.push(h); return h !== 'd8j0ntlcm91z4.cloudfront.net'; } });
  const r = payload(await p.call('jobs_wait', { jobs: [done, running, blocked, unread, 'not-a-uuid'].map((job_id, index) => ({ index, job_id })), timeout_seconds: 0 }));
  assert.deepEqual(r.jobs.map(j => j.status), ['completed', 'in_progress', 'nsfw', 'unknown', 'lookup_failed']);
  assert.deepEqual(r.jobs[0].results, [{ url: 'https://d8j0ntlcm91z4.cloudfront.net/out/1.png' }]);
  assert.equal(r.all_terminal, false);
  assert.ok(logs.some(l => l.event === 'dev_hf_platform_output_host_not_allowed' && l.host === 'd8j0ntlcm91z4.cloudfront.net'), 'an output host outside the allowlist is named in the log');
  assert.ok(mock.calls.every(c => c.method === 'GET'), 'polling only reads');

  const next = payload(await p.call('generate_image', { params: { model: 'nano_banana_2_1', prompt: 'Edit image 1.', aspect_ratio: '16:9', medias: [{ role: 'image_references', value: done }] } }));
  assert.ok(next.job_id);
  assert.deepEqual(mock.calls.at(-1).body.image_urls, ['https://d8j0ntlcm91z4.cloudfront.net/out/1.png'], 'a result made on this path is passed by its URL');
});

test('platform adapter: generate_video posts Seedance 2.5 to the Higgsfield reference-to-video endpoint, split by media role', async () => {
  const id = randomUUID();
  const mock = platformFetch({ submit: () => json(200, { request_id: id, status: 'queued', status_url: 'x', cancel_url: 'y' }) });
  const { p, logs } = await adapter(mock);
  const imp = async () => payload(await p.call('media_import_url', { url: 'http://localhost:3217/dev-storage/project_x/media_1/a.png', type: 'image' })).media_id;
  const [a, b] = [await imp(), await imp()];
  const r = payload(await p.call('generate_video', { params: { model: 'seedance_2_5', prompt: 'Wong Kar-wai rain. '.repeat(200), duration: 99, aspect_ratio: '5:4',
    medias: [{ role: 'image_references', value: a }, { role: 'video_references', value: b }, { role: 'audio_references', value: a }, { role: 'start_image', value: b }] } }));
  assert.deepEqual(r, { job_id: id, status: 'queued' });
  const sub = mock.calls.filter(c => c.path === '/' + SEEDANCE_ENDPOINT);
  assert.equal(sub.length, 1);
  assert.equal(SEEDANCE_ENDPOINT, 'bytedance/seedance-2.5/reference-to-video');
  const u1 = 'https://cdn.higgsfield.test/uploads/1.png', u2 = 'https://cdn.higgsfield.test/uploads/2.png';
  const { prompt, ...rest } = sub[0].body;
  assert.equal(prompt.length, 2000);
  assert.ok(!/Wong/i.test(prompt), 'the prompt is sanitized');
  assert.deepEqual(rest, { duration: 30, resolution: '480p', aspect_ratio: '16:9', bitrate_mode: 'standard', generate_audio: true, image_urls: [u1, u2], video_urls: [u2], audio_urls: [u1] });
  assert.equal(sub[0].headers.authorization, 'Key ' + KEY);
  assert.match(sub[0].headers['idempotency-key'], /^[0-9a-f-]{36}$/);
  assert.ok(logs.some(l => l.event === 'dev_hf_seedance_submit' && l.duration === 30 && l.image_urls === 2 && l.video_urls === 1 && l.audio_urls === 1));
  assert.ok(logs.some(l => l.event === 'dev_hf_seedance_submitted' && l.request_id === id));
  assert.ok(!JSON.stringify(logs).includes('test-key-secret'), 'the key is never logged');
  await p.call('generate_video', { params: { model: 'seedance_2_5', prompt: 'x', duration: 1, aspect_ratio: '9:16', medias: [{ role: 'image_references', value: a }] } });
  assert.deepEqual([mock.calls.at(-1).body.duration, mock.calls.at(-1).body.aspect_ratio], [4, '9:16'], 'duration is clamped up to 4');
  assert.ok(!mock.calls.some(c => /replicate/.test(c.url)));
});

test('platform adapter: generate_video refuses without references, maps errors like images; jobs_wait returns video.url', async () => {
  const mock = platformFetch();
  const { p } = await adapter(mock);
  const r = await p.call('generate_video', { params: { model: 'seedance_2_5', prompt: 'x' } });
  assert.deepEqual([r.isError, payload(r).error], [true, 'references_required']);
  assert.equal(mock.calls.length, 0, 'nothing reached Higgsfield');
  const withRef = async (m) => { const { p: q } = await adapter(m); const mid = payload(await q.call('media_import_url', { url: 'http://localhost:3217/dev-storage/p/m/a.png', type: 'image' })).media_id;
    return q.call('generate_video', { params: { model: 'seedance_2_5', prompt: 'x', medias: [{ role: 'image_references', value: mid }] } }); };
  assert.equal(payload(await withRef(platformFetch({ submit: () => json(422, { detail: 'bad' }) }))).error, 'higgsfield_422');
  await assert.rejects(withRef(platformFetch({ submit: () => json(503, {}) })), /higgsfield_unavailable/);

  const done = randomUUID();
  const m2 = platformFetch({ statusOf: () => ({ status: 'completed', video: { url: 'https://d8j0ntlcm91z4.cloudfront.net/out/clip.mp4' } }) });
  const { p: q } = await adapter(m2);
  const w = payload(await q.call('jobs_wait', { jobs: [{ index: 0, job_id: done }], timeout_seconds: 0 }));
  assert.deepEqual(w.jobs[0].results, [{ url: 'https://d8j0ntlcm91z4.cloudfront.net/out/clip.mp4' }]);
});

test('platform adapter: Replicate is an explicit opt-in (videoProvider replicate, needs a key)', async () => {
  assert.throws(() => higgsfieldPlatform({ key: KEY, videoProvider: 'replicate' }), /requires replicateKey/);
  assert.throws(() => higgsfieldPlatform({ key: KEY, videoProvider: 'other' }), /videoProvider/);
  const calls = [];
  const fetchImpl = async (url, init = {}) => { calls.push({ url, init }); return new Response(JSON.stringify({ id: 'pred_1', status: 'starting' }), { status: 201 }); };
  const { p } = await adapter(platformFetch(), { fetchImpl, videoProvider: 'replicate', replicateKey: 'r8_test' });
  const out = payload(await p.call('generate_video', { params: { model: 'seedance_2_5', prompt: 'x', duration: 3 } }));
  assert.equal(out.status, 'queued');
  assert.equal(calls[0].url, 'https://api.replicate.com/v1/models/bytedance/seedance-2.5/predictions');
  assert.equal(JSON.parse(calls[0].init.body).input.duration, 8);
});

// The adapter served as an MCP endpoint, as dev-local.mjs mounts it.
async function serveAdapter(t, platform, token) {
  const app = express();
  app.all('/mcp', express.json({ limit: '1mb' }), platformMcpHandler({ token, platform, version: 'test' }));
  const server = app.listen(0, '127.0.0.1'); await new Promise(r => server.on('listening', r)); t.after(() => new Promise(r => server.close(r)));
  return 'http://127.0.0.1:' + server.address().port + '/mcp';
}

test('platform MCP endpoint: only the dev grant bearer may call it; the SDK client lists the live tool shapes', async t => {
  const { p } = await adapter(platformFetch());
  const token = randomBytes(24).toString('base64url');
  const url = await serveAdapter(t, p, token);
  const init = { jsonrpc: '2.0', id: 1, method: 'initialize', params: { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 't', version: '1' } } };
  const post = auth => fetch(url, { method: 'POST', headers: { 'content-type': 'application/json', accept: 'application/json, text/event-stream', ...(auth ? { authorization: auth } : {}) }, body: JSON.stringify(init) });
  assert.equal((await post()).status, 401);
  assert.equal((await post('Bearer wrong')).status, 401);
  assert.equal((await fetch(url)).status, 405);
  const tools = await withProviderSession({ url, token, version: 'test' }, s => s.tools());
  assert.deepEqual(tools.map(x => x.name), p.tools.map(x => x.name));
});

// The whole storyboard path through the real app, SQL, queue and compositors, with the adapter as the provider and every
// Higgsfield call mocked: estimate → request → (the APPROVE press's effect) → prepare under the wave → queue submit →
// collect → ingest → dissect into frames.
test('storyboards wave through the platform path: one flare submission per frame, polled and stored whole on its time point (mocked, no spend)', async t => {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const tokenKey = randomBytes(32).toString('base64');
  const platformToken = randomBytes(24).toString('base64url');
  const requestId = randomUUID();
  let state = 'in_progress';
  const mock = platformFetch({ submit: () => json(200, { request_id: requestId, status: 'queued' }),
    statusOf: () => (state === 'completed' ? { status: 'completed', images: [{ url: 'https://d8j0ntlcm91z4.cloudfront.net/r/board.png' }] } : { status: state }) });
  let s;
  const platform = higgsfieldPlatform({ key: KEY, base: BASE, fetchImpl: mock.fetchImpl, media: memoryMediaStore(), sleep: async () => {},
    // the stack's signed URLs are https://storage.test/<path>; dev-local reads its own /dev-storage/ files the same way
    readInput: async url => { const path = new URL(url).pathname.slice(1); return { bytes: await s.repo.download(path), mime: 'image/png' }; } });
  const url = await serveAdapter(t, platform, platformToken);
  // The provider's result, served by the fixture CDN: a 16:9 2×2 grid with texture, so every frame passes its blank check.
  const noise = Buffer.alloc(2016 * 1134 * 3);
  for (let i = 0; i < noise.length; i++) noise[i] = (i * 7919) % 251;
  const grid = await sharp(noise, { raw: { width: 2016, height: 1134, channels: 3 } }).png().toBuffer();
  const fetched = [];
  s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' },
    env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token, PROVIDER_TOKEN_KEY: tokenKey, PROVIDER_DISPATCH_ENABLED: 'true' },
    discover: async () => ({ resource: url, issuer: PLATFORM_AS, as: {} }),
    fetchOutput: async (_provider, out, o) => { fetched.push(out); return { bytes: grid, ...verifyOutput(grid, 'image/png', o.expectedKind), source_host: new URL(out).hostname }; } });
  t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  // dev-local seeds this grant when Higgsfield's MCP refuses the platform key: the adapter's bearer, sealed like any grant.
  await s.db.query("select public.mwcp_provider('conn_put',$1::jsonb)", [JSON.stringify({ owner: users[0], provider: 'higgsfield', authorization_server: PLATFORM_AS, client_id: 'dev-local',
    access_enc: sealer(tokenKey).seal(platformToken), scope: 'openid email offline_access' })]);
  const ok = r => { assert.equal(r.isError, undefined, r.content?.[0]?.text); return r._meta?.['mw/payload'] ?? r._meta?.['mw/execution'] ?? r.structuredContent; };
  const call = (name, args) => s.call(name, args, { client: 'chatgpt' });

  // Story Atom says one board of three time points needs its storyboard.
  const tps = [1, 2, 3].map(n => 'time_point_000' + n);
  sa.state.required.set(users[0] + ':' + PROJECT + ':' + WS, [{ node: tps[0], slot: 'storyboard', kind: 'board', time_point: tps[0], time_points: tps }]);
  const req = ok(await call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'storyboards', idempotency_key: 'dev-platform-wave-01' }));
  assert.deepEqual(req.items.map(i => [i.key, i.route, i.model, i.frames, i.credits]), tps.map(tp => [tps[0] + ':board_frame:' + tp, 'board_frame', 'nano_banana_2_1', 1, 1.5]));
  assert.equal(req.state, 'pending_approval');
  assert.equal(mock.calls.length, 0, 'freezing the wave reaches no provider');

  // The person's APPROVE press (verified by Story Atom in the real flow) ends in this wave approval.
  await s.db.query('select public.mwcp_wave_approve($1,$2,$3,$4)', [users[0], req.wave_id, req.manifest_hash, req.version]);

  // The board's inputs are built by code, then the item is prepared under the approved wave: admitted without another approval.
  const put = async (w, h, color) => {
    const bytes = await sharp({ create: { width: w, height: h, channels: 3, background: color } }).png().toBuffer();
    const m = await media(s.db, 'reserve_media_upload', { project_id: PROJECT, filename: 'in.png', mime_type: 'image/png', size: bytes.length, idempotency_key: 'put-' + randomUUID() });
    await s.repo.store(m.object_path, bytes, 'image/png');
    await media(s.db, 'finalize_media_upload', { project_id: PROJECT, media_id: m.media_id, idempotency_key: 'fin-' + randomUUID() });
    return m.media_id;
  };
  // The location's pictures are linked where the frame prepare reads them (its top-down and its icon).
  const topdown = await put(2048, 1152, '#ccc'), icon = await put(1024, 1024, '#999');
  await media(s.db, 'node_link', { project_id: PROJECT, media_id: topdown, node: 'location_lighthouse', role: 'reference', slot: 'location_topdown', workspace_id: WS, idempotency_key: 'dev-platform-loc-top' });
  await media(s.db, 'node_link', { project_id: PROJECT, media_id: icon, node: 'location_lighthouse', role: 'icon', slot: 'location_icon', workspace_id: WS, idempotency_key: 'dev-platform-loc-icon' });
  // The board as Story Atom reads it, under every time point's key (its board_inputs answers by time point).
  const boardObj = { node: tps[0], style_line: 'Ink and watercolour, storm light.', cast: [], props: [],
    location: { node: 'location_lighthouse', name: 'Lighthouse' },
    time_points: tps.map(time_point => ({ time_point, source: 'The keeper climbs.', action: 'The keeper climbs.', dialogue: [] })) };
  sa.state.boards = new Map(tps.map(tp => [tp, boardObj]));
  const item = req.items[0];
  const job = ok(await call('prepare_wave_item', { project_id: PROJECT, wave_id: req.wave_id, item: item.key, provider: 'higgsfield', idempotency_key: 'dev-platform-frame-01' }));
  assert.equal(job.state, 'approved', 'the wave approval admits the job');
  assert.equal(mock.calls.length, 0, 'preparing reaches no provider');

  // The queue submits it: inputs uploaded, then exactly one flare call, the only paid request.
  await s.app.locals.queue.tick();
  assert.equal(mock.count('/files/generate-upload-url'), 1, 'the one frame input: its location sheet');
  const flare = mock.calls.filter(c => c.path === '/' + FLARE_ENDPOINT);
  assert.equal(flare.length, 1);
  assert.equal(flare[0].body.aspect_ratio, '16:9');
  assert.deepEqual([flare[0].body.resolution, flare[0].body.quality, flare[0].body.image_urls.length], ['1k', 'high', 1], 'a board frame is 1k on the dev flare stand-in (no Replicate key here)');
  assert.match(flare[0].body.prompt, /keeper climbs/);
  assert.equal((await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: job.job_id })).state, 'response_received');

  // Polling while it runs stores nothing; once completed the result is vetted and stored whole on its own time point.
  await s.app.locals.queue.tick();
  assert.equal(fetched.length, 0);
  state = 'completed';
  await s.app.locals.queue.tick();
  assert.deepEqual(fetched, ['https://d8j0ntlcm91z4.cloudfront.net/r/board.png']);
  const done = await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: job.job_id });
  assert.equal(done.state, 'ingested');
  assert.equal(done.outputs[0].provider_job_id, requestId);
  const links = (await media(s.db, 'node_links', { project_id: PROJECT, node: tps[0] })).links;
  assert.deepEqual(links.filter(l => l.role === 'frame').map(l => [l.slot, l.time_point, l.workspace_id]), [['storyboard_frame', tps[0], WS]], 'the frame lands on its own time point');
  for (const tp of tps.slice(1)) {
    const later = (await media(s.db, 'node_links', { project_id: PROJECT, node: tp })).links;
    assert.equal(later.filter(l => l.role === 'frame').length, 0, tp + ': no frame exists for a time point that was not prepared');
  }
  assert.equal(mock.calls.filter(c => c.path === '/' + FLARE_ENDPOINT).length, 1, 'never resubmitted');
});

test('platform path: a lost submit (503 or network) is recorded as an unknown outcome and is never resubmitted (mocked, no spend)', async t => {
  const tokenKey = randomBytes(32).toString('base64'), platformToken = randomBytes(24).toString('base64url');
  const mock = platformFetch({ submit: () => json(503, {}) });
  const platform = higgsfieldPlatform({ key: KEY, base: BASE, fetchImpl: mock.fetchImpl, media: memoryMediaStore(), readInput: async () => { throw Error('no inputs here'); } });
  const url = await serveAdapter(t, platform, platformToken);
  const s = await stack({ env: { PROVIDER_TOKEN_KEY: tokenKey, PROVIDER_DISPATCH_ENABLED: 'true' }, discover: async () => ({ resource: url, issuer: PLATFORM_AS, as: {} }) });
  t.after(s.close);
  await s.db.query("select public.mwcp_provider('conn_put',$1::jsonb)", [JSON.stringify({ owner: users[0], provider: 'higgsfield', authorization_server: PLATFORM_AS, client_id: 'dev-local',
    access_enc: sealer(tokenKey).seal(platformToken), scope: 'openid' })]);
  const prep = (await s.call('prepare_provider_job', { project_id: PROJECT, provider: 'higgsfield', route: 'style_transfer', tool: 'generate_image', prompt_field: 'params.prompt',
    prompt: 'A lighthouse in a storm, poster.', arguments: { params: { model: 'nano_banana_2_1' } }, idempotency_key: 'dev-platform-lost-01' }))._meta['mw/execution'];
  assert.equal(prep.state, 'prepared');
  // An unapproved job never reaches the adapter.
  assert.equal((await s.call('execute_provider_job', { project_id: PROJECT, job_id: prep.job_id, expected_version: prep.version })).isError, true);
  assert.equal(mock.calls.length, 0);
  const a = (await s.db.query('select public.mwcp_execution_approve($1,$2,$3,$4) result', [users[0], prep.job_id, prep.manifest_hash, prep.version])).rows[0].result;
  const sent = await s.call('execute_provider_job', { project_id: PROJECT, job_id: prep.job_id, expected_version: a.version });
  const state = (await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: prep.job_id })).state;
  assert.equal(state, 'needs_reconciliation', JSON.stringify(sent.content?.[0]?.text));
  assert.equal(mock.count('/' + FLARE_ENDPOINT), 1);
  await s.call('execute_provider_job', { project_id: PROJECT, job_id: prep.job_id, expected_version: a.version });
  assert.equal(mock.count('/' + FLARE_ENDPOINT), 1, 'an unknown outcome is never resubmitted');
});
