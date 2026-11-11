import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { verifyOutput } from '../src/core/execution/provider-output.js';
import { replicateImages, REPLICATE_ZIMAGE_MODEL } from '../src/core/execution/replicate-images.js';
import { nativeHiggsfield, SEEDANCE_ENDPOINT, SEEDANCE_PROMPT_MAX } from '../src/core/execution/native-higgsfield.js';
import { selectRoute, usageOf } from '../src/core/execution/native.js';
import { finalPromptOf } from '../src/core/execution/jobs.js';
import { stylePrompt, STYLE_SIZE } from '../src/core/compose/style-generate.js';

// Native routes (Nik D-20261031-122): no connected provider, Morpheus Wire's own keys. Every network call here is a mock: nothing is spent.
const WS = 'workspace_trailer';
const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const ok = r => { assert.equal(r.isError, undefined, r.content?.[0]?.text); return r._meta?.['mw/payload'] ?? r._meta?.['mw/execution'] ?? r.structuredContent; };

// A mocked Replicate: Z-Image and Nano Banana predictions, reads and files.
function replicateMock() {
  const calls = [];
  const fetchImpl = async (url, init = {}) => {
    const u = new URL(url);
    calls.push({ method: init.method || 'GET', url: u.href, headers: init.headers || {}, body: typeof init.body === 'string' ? JSON.parse(init.body) : init.body });
    if (init.method === 'POST' && u.pathname === '/v1/models/prunaai/z-image-turbo/predictions') return json(201, { id: 'zimg0abc123xyz', status: 'succeeded', output: ['https://replicate.delivery/x/style.png'] });
    if (init.method === 'POST' && u.pathname === '/v1/models/google/nano-banana-2.1/predictions') return json(201, { id: 'nano0abc123xyz', status: 'starting' });
    throw Error('unexpected network call ' + (init.method || 'GET') + ' ' + u.href);
  };
  return { fetchImpl, calls };
}

test('selectRoute: one function chooses; omitted provider is native, a connected provider is honoured, an unconnected one is refused, a missing key fails loudly', async () => {
  const connected = { providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }) }, owner: users[0] };
  const none = { providers: { list: async () => ({ connections: [] }) }, owner: users[0] };
  const withKeys = ctx => ({ ...ctx, replicate: {}, higgsfield: {} });
  // images
  assert.deepEqual((await selectRoute(withKeys(connected), { route: 'cast_turnaround' })).source, 'native', 'omitted: native even when the person is connected');
  assert.deepEqual(await selectRoute(withKeys(connected), { route: 'cast_turnaround', provider: 'higgsfield' }), { source: 'connected', provider: 'higgsfield' });
  // Owner decision 2026-11-11 (D2): a chosen provider is used or refused, never silently swapped for the Wallet.
  await assert.rejects(selectRoute(withKeys(none), { route: 'cast_turnaround', provider: 'higgsfield' }), err => err.message === 'provider_not_connected', 'named but not connected: refused');
  // video
  const video = await selectRoute(withKeys(none), { route: 'clip' });
  assert.deepEqual([video.source, video.engine], ['native', 'higgsfield']);
  // loud, early failures
  await assert.rejects(selectRoute({ ...none, replicate: null, higgsfield: {} }, { route: 'cast_turnaround' }), err => err.message === 'replicate_not_configured' && err.status === 503);
  await assert.rejects(selectRoute({ ...none, replicate: {}, higgsfield: null }, { route: 'clip' }), err => err.message === 'higgsfield_key_not_configured' && err.status === 503);
  await assert.rejects(selectRoute(withKeys(none), { route: 'voiceover' }), err => err.message === 'native_route_unavailable');
  await assert.rejects(selectRoute(withKeys(none), { route: 'cast_turnaround', provider: 'nowhere' }), /provider_not_supported/);
});

test('the server-key Higgsfield adapter: null without the key; Key auth, one Seedance request, jobs_wait mapped; the key is never in a result', async () => {
  assert.equal(nativeHiggsfield({}), null);
  const calls = [];
  const fetchImpl = async (url, init = {}) => {
    const u = new URL(url);
    calls.push({ method: init.method || 'GET', path: u.pathname.slice(1), headers: init.headers || {}, body: typeof init.body === 'string' ? JSON.parse(init.body) : init.body });
    if (u.pathname === '/files/generate-upload-url') return json(200, { upload_url: 'https://upload.test/put', public_url: 'https://cdn.test/in.png' });
    if (u.hostname === 'upload.test') return new Response('', { status: 200 });
    if (u.hostname === 'storage.test') return new Response(await sharp({ create: { width: 64, height: 64, channels: 3, background: '#888' } }).png().toBuffer(), { status: 200, headers: { 'content-type': 'image/png' } });
    if (u.pathname === '/' + SEEDANCE_ENDPOINT) return json(200, { request_id: '11111111-2222-4333-8444-555555555555', status: 'queued' });
    if (u.pathname.startsWith('/requests/')) return json(200, { status: 'completed', video: { url: 'https://cdn.test/clip.mp4' } });
    throw Error('unexpected ' + u.href);
  };
  const h = nativeHiggsfield({ HIGGSFIELD_API_KEY: 'id:secret-value' }, fetchImpl);
  const session = h.session();
  assert.deepEqual((await session.tools()).map(t => t.name), ['generate_video', 'media_import_url', 'jobs_wait']);
  const imported = JSON.parse((await session.call('media_import_url', { url: 'https://storage.test/in.png', type: 'image' })).content[0].text);
  assert.match(imported.media_id, /^hfp_[0-9a-f]{32}$/);
  const sent = await session.call('generate_video', { params: { model: 'seedance_2_5', prompt: 'A slow push-in.', duration: 16, medias: [{ role: 'image_references', value: imported.media_id }] } });
  assert.equal(JSON.parse(sent.content[0].text).job_id, '11111111-2222-4333-8444-555555555555');
  const video = calls.find(c => c.path === SEEDANCE_ENDPOINT);
  assert.equal(video.headers.Authorization, 'Key id:secret-value');
  assert.deepEqual([video.body.resolution, video.body.generate_audio, video.body.image_urls], ['480p', true, ['https://cdn.test/in.png']]);
  const wait = JSON.parse((await session.call('jobs_wait', { jobs: [{ index: 0, job_id: '11111111-2222-4333-8444-555555555555' }], timeout_seconds: 0 })).content[0].text);
  assert.deepEqual([wait.jobs[0].status, wait.jobs[0].results], ['completed', [{ url: 'https://cdn.test/clip.mp4' }]]);
  const unknown = await session.call('generate_video', { params: { model: 'seedance_2_5', prompt: 'x', medias: [{ role: 'image_references', value: 'hfp_' + '0'.repeat(32) }] } });
  assert.equal(unknown.isError, true, 'an import that is not held is refused before any paid call');
  assert.equal(calls.filter(c => c.path === SEEDANCE_ENDPOINT).length, 1);
});

test('a native image job with NO connected provider: prepared on the native route, approved, submitted once to Replicate, usage recorded on the job', async t => {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const mock = replicateMock();
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' },
    env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token, PROVIDER_DISPATCH_ENABLED: 'true' }, replicate: replicateImages({ REPLICATE_API_TOKEN: 'r8_test' }, mock.fetchImpl) });
  t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  const call = (name, args) => s.call(name, args, { client: 'chatgpt' });

  const job = ok(await call('prepare_provider_job', { project_id: PROJECT, route: 'studio_image', prompt: 'A lighthouse at dusk.', arguments: { params: {} }, idempotency_key: 'native-image-0001' }));
  assert.equal(job.state, 'prepared');
  const stored = await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: job.job_id });
  assert.deepEqual([stored.spec.provider, stored.spec.tool, stored.spec.dispatch], ['higgsfield', 'generate_image', 'replicate']);
  assert.deepEqual([stored.spec.native.engine, stored.spec.native.credential, stored.spec.native.owner, stored.spec.native.route, stored.spec.native.model],
    ['replicate', 'server', users[0], 'studio_image', 'nano_banana_2_1']);
  assert.deepEqual(job.native, stored.spec.native, 'the job read shows it');
  assert.equal(job.usage.native, true);
  assert.equal(job.usage.estimate.credits, 1.5);
  assert.equal(mock.calls.length, 0, 'preparing reaches no provider');
  // Runway is not a job provider; a bad route fails at the schema/early.
  const runway = await call('prepare_provider_job', { project_id: PROJECT, route: 'studio_image', provider: 'runway', prompt: 'x', idempotency_key: 'native-image-0002' });
  assert.equal(runway.isError, true);

  await s.repo.approveExecution(users[0], job.job_id, stored.manifest_hash, stored.version);
  await s.app.locals.queue.tick();
  const posts = mock.calls.filter(c => c.method === 'POST');
  assert.equal(posts.length, 1, 'one paid request');
  // studio_image is not a grounded route: Google search is opt-in (replicate-images.js nanoBananaInput), so it is sent off.
  assert.equal(posts[0].body.input.google_search || posts[0].body.input.image_search, false);
  const read = ok(await call('read_provider_job', { project_id: PROJECT, job_id: job.job_id }));
  // final_prompt: the prepare result, the stored read and the Replicate payload carry the same exact string.
  assert.equal(posts[0].body.input.prompt, 'A lighthouse at dusk.');
  assert.equal(job.final_prompt, posts[0].body.input.prompt);
  assert.equal(read.final_prompt, posts[0].body.input.prompt);
  assert.equal(read.state, 'response_received');
  assert.deepEqual([read.usage.owner, read.usage.route, read.usage.model, read.usage.native, read.usage.estimate.credits], [users[0], 'studio_image', 'nano_banana_2_1', true, 1.5]);
  assert.ok(read.usage.submitted_at, 'submit time recorded');
  const row = await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: job.job_id });
  assert.equal(row.response._meta['mw/usage'].owner, users[0], 'stored on the job response (mwcp_execution_jobs.response._meta)');
  assert.equal(usageOf(row).native, true);
});

test('prepare without a native key fails early with a clear code; nothing is stored', async t => {
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' } }); t.after(s.close);
  const r = await s.call('prepare_provider_job', { project_id: PROJECT, route: 'studio_image', prompt: 'x', idempotency_key: 'native-nokey-0001' }, { client: 'chatgpt' });
  assert.equal(r.isError, true);
  assert.match(JSON.stringify(r), /replicate_not_configured/);
  assert.equal((await s.db.query('select count(*)::int n from public.mwcp_execution_jobs')).rows[0].n, 0);
});

test('generate_style_reference: one Z-Image picture from words, stored clean, free, with the show-and-confirm step; a repeat is not a second run', async t => {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const mock = replicateMock();
  const png = await sharp({ create: { width: STYLE_SIZE[0], height: STYLE_SIZE[1], channels: 3, background: '#335577' } }).png().toBuffer();
  const fetched = [];
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token },
    replicate: replicateImages({ REPLICATE_API_TOKEN: 'r8_test' }, mock.fetchImpl),
    fetchOutput: async (provider, url, o) => { fetched.push(url); return { bytes: png, ...verifyOutput(png, 'image/png', o.expectedKind), source_host: new URL(url).hostname }; } });
  t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  const call = (name, args) => s.call(name, args, { client: 'chatgpt' });
  const args = { project_id: PROJECT, workspace_id: WS, look: 'Soft ink and watercolour, storm light, muted teal and amber.', context: 'A coastal story.', idempotency_key: 'style-gen-0001' };
  const r = ok(await call('generate_style_reference', args));
  const post = mock.calls.find(c => c.method === 'POST');
  assert.equal(post.url, 'https://api.replicate.com/v1/models/' + REPLICATE_ZIMAGE_MODEL + '/predictions');
  assert.equal(r.final_prompt, post.body.input.prompt, 'generate_style_reference shows the exact prompt sent to Z-Image');
  assert.deepEqual([post.body.input.width, post.body.input.height, post.body.input.output_format], [...STYLE_SIZE, 'png']);
  assert.match(post.body.input.prompt, /Soft ink and watercolour/);
  assert.deepEqual([r.status, r.linked, r.price.credits, r.price.charged_to_person, r.price.requires_approval], ['ready', false, 0, false, false]);
  assert.match(r.url, /^https:\/\//);
  assert.deepEqual([r.next_action.kind, r.next_action.link.tool, r.next_action.link.arguments.role, r.next_action.link.arguments.slot, r.next_action.link.arguments.node],
    ['show_then_confirm', 'link_node_media', 'style_ref', 'style_reference', WS]);
  const stored = await s.db.query('select variant, metadata from public.mwcp_media where media_id=$1', [r.media_id]);
  assert.equal(stored.rows[0].variant, 'clean');
  assert.equal(stored.rows[0].metadata.source, 'generated');
  assert.equal(stored.rows[0].metadata.selection_asserted_by, 'pending_person_confirmation');
  assert.equal(r.usage.owner, users[0]);
  // Same key: the same picture, no second model run.
  const again = ok(await call('generate_style_reference', args));
  assert.equal(again.media_id, r.media_id);
  assert.equal(mock.calls.filter(c => c.method === 'POST').length, 1);
  // Regenerate with a note: a new key, a new run, the note in the prompt.
  const redo = ok(await call('generate_style_reference', { ...args, idempotency_key: 'style-gen-0002', note: 'Less saturated.', regenerate_of: r.media_id }));
  assert.notEqual(redo.media_id, r.media_id);
  assert.equal(redo.regenerate_of, r.media_id);
  assert.match(mock.calls.filter(c => c.method === 'POST')[1].body.input.prompt, /Less saturated/);
  assert.equal(stylePrompt({ look: 'a', context: undefined, note: undefined }).endsWith('.'), true);
});

test('generate_style_reference without a Replicate key fails loudly and stores nothing', async t => {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  const r = await s.call('generate_style_reference', { project_id: PROJECT, workspace_id: WS, look: 'Ink wash.', idempotency_key: 'style-gen-0003' }, { client: 'chatgpt' });
  assert.equal(r.isError, true);
  assert.match(JSON.stringify(r), /replicate_not_configured/);
});

// generate_all freezes every countable wave as ONE wave; /internal/approve_wave approves it on its exact binding.
test('generate_all: one list, one total, one handle (a wave id); review_wave and approve_wave take it; stale bindings are 409; the price comes back', async t => {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  const call = (name, args) => s.call(name, args, { client: 'chatgpt' });
  sa.state.graph = { ...sa.state.graph, style_line: 'Oil paint.', name: 'Subject', appearance: 'red coat', age: '38', wardrobe: 'red coat', look: 'brass key' };
  sa.require(users[0], PROJECT, WS, [{ node: 'character_julie', slot: 'cast_turnaround', kind: 'cast' }, { node: 'prop_key', slot: 'prop_base', kind: 'prop' }]);
  const g = ok(await call('generate_all', { project_id: PROJECT, workspace_id: WS, idempotency_key: 'generate-all-0001' }));
  assert.match(g.handle, /^wave_[0-9a-f]{32}$/);
  assert.equal(g.handle, g.wave_id);
  assert.equal(g.items.length, 2);
  assert.equal(g.total.estimate_credits, g.items.reduce((n, i) => n + i.credits, 0));
  assert.equal(g.list.length, 2);
  assert.deepEqual([g.approve.wave_id, g.approve.manifest_hash, g.approve.expected_version], [g.wave_id, g.manifest_hash, g.version]);
  assert.equal(g.state, 'pending_approval');
  // Repeating the same key reads the same wave back.
  assert.equal(ok(await call('generate_all', { project_id: PROJECT, workspace_id: WS, idempotency_key: 'generate-all-0001' })).wave_id, g.wave_id);

  const post = (path, body, { user = users[0], auth = sa.token } = {}) => fetch(s.url + path, { method: 'POST',
    headers: { 'content-type': 'application/json', ...(auth ? { authorization: 'Bearer ' + auth } : {}), ...(user ? { 'x-user-id': user } : {}) }, body: JSON.stringify(body) });
  const review = await post('/internal/review_wave', { project_id: PROJECT, workspace_id: WS, wave_id: g.handle });
  assert.equal((await review.json()).state, 'pending_approval');
  const { createHash } = await import('node:crypto');
  const { canonicalJson } = await import('../src/core/press.js');
  const items_hash = createHash('sha256').update(canonicalJson(g.items)).digest('hex');
  const body = { project_id: PROJECT, workspace_id: WS, wave_id: g.handle, manifest_hash: g.manifest_hash, expected_version: g.version, estimate_credits: Number(g.estimate_credits), items_hash };
  // No price blocking (owner decision 2026-11-09): a different estimate is not a stale binding; the version, manifest and items still are.
  for (const bad of [{ expected_version: g.version + 1 }, { manifest_hash: 'a'.repeat(64) }, { items_hash: 'b'.repeat(64) }]) {
    assert.equal((await post('/internal/approve_wave', { ...body, ...bad })).status, 409, JSON.stringify(bad));
  }
  assert.equal((await post('/internal/approve_wave', { ...body, workspace_id: 'workspace_other' })).status, 403, 'another workspace');
  assert.equal((await post('/internal/approve_wave', body, { auth: null })).status, 401);
  assert.equal((await s.repo.wave(users[0], 'read', { project_id: PROJECT, wave_id: g.handle })).state, 'pending_approval', 'refusals approve nothing');
  const done = await post('/internal/approve_wave', body);
  assert.equal(done.status, 200);
  const approved = await done.json();
  assert.deepEqual([approved.state, approved.version, approved.price.estimate_credits, approved.price.items], ['approved', g.version + 1, Number(g.estimate_credits), 2]);
  assert.equal((await post('/internal/approve_wave', body)).status, 409, 'a second press on the same binding is stale');
  assert.equal((await s.db.query('select count(*)::int n from public.mwcp_execution_jobs')).rows[0].n, 0, 'approving admits no job by itself');
});

test('generate_all with nothing missing says so, needs no approval, and a wave the graph cannot count yet is named in later', async t => {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  sa.require(users[0], PROJECT, WS, []);
  const r = ok(await s.call('generate_all', { project_id: PROJECT, workspace_id: WS, idempotency_key: 'generate-all-0002' }, { client: 'chatgpt' }));
  assert.equal(r.state, 'nothing_to_make');
  assert.equal((await s.db.query('select count(*)::int n from public.mwcp_waves')).rows[0].n, 0);
});

test('final_prompt of a native Seedance job is the exact prompt the Higgsfield request carries, including the 2000-character cut', async () => {
  const bodies = [];
  const fetchImpl = async (url, init = {}) => {
    const u = new URL(url);
    if (u.pathname === '/files/generate-upload-url') return json(200, { upload_url: 'https://upload.test/put', public_url: 'https://cdn.test/in.png' });
    if (u.hostname === 'upload.test') return new Response('', { status: 200 });
    if (u.hostname === 'storage.test') return new Response(await sharp({ create: { width: 64, height: 64, channels: 3, background: '#888' } }).png().toBuffer(), { status: 200, headers: { 'content-type': 'image/png' } });
    if (u.pathname === '/' + SEEDANCE_ENDPOINT) { bodies.push(JSON.parse(init.body)); return json(200, { request_id: '11111111-2222-4333-8444-555555555555', status: 'queued' }); }
    throw Error('unexpected ' + u.href);
  };
  const session = nativeHiggsfield({ HIGGSFIELD_API_KEY: 'id:secret-value' }, fetchImpl).session();
  const imported = JSON.parse((await session.call('media_import_url', { url: 'https://storage.test/in.png', type: 'image' })).content[0].text);
  for (const prompt of ['[Image1] is the Director Board. 0-8s: a slow push-in.', 'long beat. '.repeat(300)]) {
    const spec = { native: { engine: 'higgsfield' }, prompt_field: 'params.prompt', arguments: { params: { model: 'seedance_2_5', prompt, duration: 16, medias: [] } } };
    await session.call('generate_video', { params: { ...spec.arguments.params, medias: [{ role: 'image_references', value: imported.media_id }] } });
    assert.equal(finalPromptOf(spec), bodies.at(-1).prompt);
  }
  assert.equal(bodies.at(-1).prompt.length, SEEDANCE_PROMPT_MAX);
  // A spec without a prompt string has no final prompt; a connected provider's prompt is sent unchanged.
  assert.equal(finalPromptOf({ arguments: { params: {} } }), null);
  assert.equal(finalPromptOf({ arguments: { params: { prompt: 'x'.repeat(2500) } } }).length, 2500);
});
