import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { createHash } from 'node:crypto';
import { users, PROJECT, readyMedia } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { canonicalJson } from '../src/core/press.js';
import { verifyOutput } from '../src/core/execution/provider-output.js';
import { replicateImages, REPLICATE_NANO_MODEL, REPLICATE_ZIMAGE_MODEL } from '../src/core/execution/replicate-images.js';
import { NATIVE_MEDIA_TOOLS } from '../src/core/native-media.js';
import { approveFrozenWave, approveWaveInput, confirmConversationWave, prepareApprovedWave, prepareKey } from '../src/core/execution/conversation-approval.js';
import { waveJobKey } from '../src/core/execution/jobs.js';
import { readWavePreparation } from '../src/core/execution/wave-preparation-status.js';
import { priceSlot } from '../src/core/execution/waves.js';
import { CAST_TEMPLATE } from '../src/core/compose/cast-template.js';

// Web Studio functions an agent must reach through the story-atom /mcp connector (text only, same code paths). Every call here goes through
// POST /internal/native_media, the door story-atom's bridge uses, so a tool that the catalog drops is a failure here, not a static list check.
const WS = 'workspace_trailer';
const ALL = ['projects:read', 'projects:write', 'media:read', 'media:write'];
const READ = ['projects:read', 'media:read'];
const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

function replicateMock() {
  const calls = [];
  const fetchImpl = async (url, init = {}) => {
    const u = new URL(url);
    calls.push({ method: init.method || 'GET', path: u.pathname, body: typeof init.body === 'string' ? JSON.parse(init.body) : init.body });
    if (init.method === 'POST' && u.pathname === '/v1/models/prunaai/z-image-turbo/predictions') return json(201, { id: 'zimg0abc123xyz', status: 'succeeded', output: ['https://replicate.delivery/x/a.png'] });
    if (init.method === 'POST' && u.pathname === '/v1/models/google/nano-banana-2.1/predictions') return json(201, { id: 'nano0abc123xyz', status: 'succeeded', output: ['https://replicate.delivery/x/b.png'] });
    throw Error('unexpected network call ' + (init.method || 'GET') + ' ' + u.href);
  };
  return { fetchImpl, calls };
}
async function wired(t, extra = {}) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const mock = replicateMock();
  const png = await sharp({ create: { width: 800, height: 800, channels: 3, background: '#445566' } }).png().toBuffer();
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token },
    replicate: replicateImages({ REPLICATE_API_TOKEN: 'r8_test' }, mock.fetchImpl),
    fetchOutput: async (_p, url, o) => ({ bytes: png, ...verifyOutput(png, 'image/png', o.expectedKind), source_host: new URL(url).hostname }), ...extra });
  t.after(s.close); sa.state.tokens.set(s.token, { user_id: users[0] });
  const post = (path, body) => fetch(s.url + path, { method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + sa.token, 'x-user-id': users[0] }, body: JSON.stringify(body) });
  const catalog = async scopes => (await (await post('/internal/native_media', { action: 'catalog', scopes })).json()).tools;
  const native = async (name, args = {}, scopes = ALL) => { const r = await post('/internal/native_media', { action: 'call', scopes, name, arguments: args }); return { status: r.status, body: await r.json() }; };
  return { sa, s, mock, catalog, native, post: (path, body, { user = users[0] } = {}) => fetch(s.url + path, { method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + sa.token, 'x-user-id': user }, body: JSON.stringify(body) }) };
}

test('the native catalog serves review_results, submit_review, approve_storyboard, explore_image, compose_style_sheet and import_exploration_image, each under its own scopes', async t => {
  const w = await wired(t);
  const names = ['review_results', 'submit_review', 'approve_storyboard', 'explore_image', 'compose_style_sheet', 'import_exploration_image'];
  for (const n of names) assert.ok(NATIVE_MEDIA_TOOLS.includes(n), n);
  const all = await w.catalog(ALL);
  for (const n of names) assert.ok(all.some(x => x.name === n), 'served: ' + n);
  const scopesOf = n => all.find(x => x.name === n).securitySchemes[0].scopes;
  assert.deepEqual(scopesOf('review_results').sort(), ['media:read', 'projects:read']);
  assert.deepEqual(scopesOf('approve_storyboard'), ['projects:write']);
  for (const n of ['submit_review', 'explore_image']) assert.ok(scopesOf(n).includes('media:write'), n);
  const read = (await w.catalog(READ)).map(x => x.name);
  assert.ok(read.includes('review_results'));
  for (const n of ['submit_review', 'approve_storyboard', 'explore_image']) assert.ok(!read.includes(n), 'a read-only grant does not see ' + n);
  assert.equal((await w.native('approve_storyboard', { project_id: PROJECT, workspace_id: WS, board: 'board_0001' }, READ)).status, 403);
});

test('review_results, submit_review and approve_storyboard run their real handlers through the native door', async t => {
  const w = await wired(t);
  w.sa.require(users[0], PROJECT, WS, [{ node: 'character_julie', slot: 'cast_turnaround', kind: 'cast' }]);
  const requested = await w.s.call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'references', idempotency_key: 'parity-wave-0001' }, { client: 'chatgpt' });
  const wave = requested._meta['mw/payload'];
  const items_hash = createHash('sha256').update(canonicalJson(wave.items)).digest('hex');
  const approved = await w.post('/internal/approve_wave', { project_id: PROJECT, workspace_id: WS, wave_id: wave.wave_id, manifest_hash: wave.manifest_hash, expected_version: wave.version, estimate_credits: Number(wave.estimate_credits), items_hash });
  assert.equal(approved.status, 200);
  const review = await w.native('review_results', { project_id: PROJECT, wave_id: wave.wave_id });
  // The wave has not finished, so the real handler refuses it by name: the catalog served the tool and the handler ran.
  assert.deepEqual([review.status, review.body.error], [409, 'wave_not_finished']);
  const submit = await w.native('submit_review', { project_id: PROJECT, wave_id: wave.wave_id, decisions: [{ item: 'job_nothing', decision: 'redo', note: 'hands wrong' }] });
  assert.deepEqual([submit.status, submit.body.error], [409, 'wave_not_finished']);
  const approve = await w.native('approve_storyboard', { project_id: PROJECT, workspace_id: WS, board: 'board_0001' });
  assert.equal(approve.status, 404);
  assert.match(JSON.stringify(approve.body), /storyboard_not_found/);
});

test('explore_image: Z-Image with no reference, Nano Banana 2.1 with one; stored clean, free, usage recorded, a repeat is not a second run, the id feeds import_exploration_image', async t => {
  const w = await wired(t);
  const args = { project_id: PROJECT, prompt: 'A rain-soaked harbour at dusk, painted look, one lamp lit.', size: '16:9', idempotency_key: 'explore-img-0001' };
  const first = await w.native('explore_image', args);
  assert.equal(first.status, 200, JSON.stringify(first.body));
  const d = first.body.data;
  const post = w.mock.calls.find(c => c.method === 'POST');
  assert.equal(post.path, '/v1/models/' + REPLICATE_ZIMAGE_MODEL + '/predictions');
  assert.deepEqual([post.body.input.width, post.body.input.height, post.body.input.output_format], [1328, 752, 'png']);
  assert.match(post.body.input.prompt, /rain-soaked harbour/);
  assert.equal(d.final_prompt, post.body.input.prompt, 'explore_image (Z-Image) shows the exact prompt sent');
  assert.deepEqual([d.status, d.linked, d.paid, d.price.credits, d.price.requires_approval, d.model], ['ready', false, false, 0, false, REPLICATE_ZIMAGE_MODEL]);
  assert.deepEqual([d.usage.owner, d.usage.route, d.usage.native, d.usage.prediction_id], [users[0], 'exploration', true, 'zimg0abc123xyz']);
  assert.match(d.url, /^https:\/\//);
  const row = (await w.s.db.query('select variant, status, metadata from public.mwcp_media where media_id=$1', [d.media_id])).rows[0];
  assert.deepEqual([row.variant, row.status, row.metadata.kind], ['clean', 'ready', 'morpheus.exploration_image/v1']);
  const again = await w.native('explore_image', args);
  assert.equal(again.body.data.media_id, d.media_id);
  assert.equal(w.mock.calls.filter(c => c.method === 'POST').length, 1, 'the same key is not a second model run');
  // With a stored picture as input the Studio rule is Nano Banana 2.1 at 1K, both groundings on.
  const edited = await w.native('explore_image', { project_id: PROJECT, prompt: 'The same harbour at dawn.', size: '3:2', reference_media_ids: [d.media_id], idempotency_key: 'explore-img-0002' });
  assert.equal(edited.status, 200, JSON.stringify(edited.body));
  const nano = w.mock.calls.filter(c => c.method === 'POST')[1];
  assert.equal(nano.path, '/v1/models/' + REPLICATE_NANO_MODEL + '/predictions');
  assert.deepEqual([nano.body.input.resolution, nano.body.input.aspect_ratio, nano.body.input.google_search, nano.body.input.image_search], ['1K', '3:2', true, true]);
  assert.match(nano.body.input.image_input[0], /^data:image\/jpeg;base64,/);
  assert.equal(edited.body.data.model, REPLICATE_NANO_MODEL);
  assert.equal(edited.body.data.final_prompt, nano.body.input.prompt, 'explore_image (Nano Banana) shows the exact prompt sent');
  // The picture the person picks becomes the node's base through the same connector.
  const imported = await w.native('import_exploration_image', { project_id: PROJECT, node: 'character_julie', kind: 'cast', media_id: d.media_id, selected_by_person: true, idempotency_key: 'explore-pick-0001' });
  assert.equal(imported.status, 200, JSON.stringify(imported.body));
  assert.deepEqual([imported.body.data.media_id, imported.body.data.slot], [d.media_id, 'exploration_base']);
});

test('explore_image without a Replicate key fails loudly and stores nothing', async t => {
  const w = await wired(t, { replicate: null });
  const r = await w.native('explore_image', { project_id: PROJECT, prompt: 'A quiet kitchen.', idempotency_key: 'explore-img-0003' });
  assert.equal(r.status, 503);
  assert.match(JSON.stringify(r.body), /replicate_not_configured/);
  assert.equal((await w.s.db.query("select count(*)::int n from public.mwcp_media where metadata->>'kind'='morpheus.exploration_image/v1'")).rows[0].n, 0);
});

// ------------------------------------------------------------------ approval prepares the approved items itself (one path: prepareWaveItem)
const OWNER = 'user_julie_writer', P = 'project_julie', WAVE = 'wave_' + '1'.repeat(32);
const media = n => 'media_' + String(n).repeat(32).slice(0, 32);
const CAST = priceSlot(WS, { node: 'character_julie', slot: 'cast_turnaround', kind: 'cast' });
const TOOL = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: { prompt: { type: 'string' }, model: { type: 'string' }, aspect_ratio: { type: 'string' }, medias: { type: 'array' } } } } } };
function fakeCtx({ items = [CAST], failOn = null, failError = null, prepareWait = null } = {}) {
  const h = { prepared: [], state: 'pending_approval', approvals: 0, logs: [] };
  const wave = () => ({ project_id: P, wave_id: WAVE, workspace_id: WS, wave: 'references', state: h.state, version: h.state === 'approved' ? 2 : 1, manifest_hash: 'a'.repeat(64),
    items, jobs: [], estimate_credits: items.reduce((s, i) => s + i.credits, 0), expires_at: new Date(Date.now() + 3600_000).toISOString() });
  h.wave = wave;
  h.ctx = {
    owner: OWNER, config: {}, replicate: {}, higgsfield: {}, log: e => h.logs.push(e),
    providers: { list: async () => ({ connections: [] }), session: async (_p, _o, fn) => fn({ tools: async () => [TOOL] }) },
    storyAtom: { graphFields: async () => ({ name: 'Julie', appearance: 'red coat', age: '38', wardrobe: 'red coat', mark: 'scar', style_line: 'Oil paint.', style_ref: media('s'), story_confirmed: true }),
      verifyApprovalConfirmation: async (_o, b) => ({ valid: true, provenance: 'agent_attested_person_response', channel: 'chat', presentation_id: b.presentation_id }) },
    repo: {
      wave: async (_o, action) => { assert.equal(action, 'read'); return wave(); },
      approveWave: async () => { h.approvals++; h.state = 'approved'; return wave(); },
      execution: async (_o, action, p) => {
        assert.equal(action, 'prepare');
        if (prepareWait) await prepareWait();
        if (failOn && p.spec.route === failOn) throw failError ?? Error('preset_field_missing');
        h.prepared.push(p);
        return { job_id: 'job_' + h.prepared.length, project_id: P, state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] };
      },
      media: async (_o, action, p) => {
        if (action === 'node_links') return { links: [] };
        if (action === 'reserve_media_upload') return { media_id: media('t'), status: 'pending', object_path: 'tpl/x' };
        if (action === 'finalize_media_upload') return { media_id: p.media_id, status: 'ready' };
        if (action === 'media_capability') return p.media_id === media('t') ? { status: 'ready', media_id: p.media_id, sha256: CAST_TEMPLATE.sha256 } : { status: 'ready', media_id: p.media_id };
        throw Error('unexpected ' + action);
      },
      store: async () => {},
    },
  };
  return h;
}
const frozen = h => { const w = h.wave(); return { project_id: P, workspace_id: WS, wave_id: WAVE, manifest_hash: w.manifest_hash, expected_version: 1,
  estimate_credits: Number(w.estimate_credits), items_hash: createHash('sha256').update(canonicalJson(w.items)).digest('hex') }; };

test('approve (delegated) prepares every approved item with no provider argument, keyed as the Studio keys it; a repeat prepares nothing twice', async () => {
  const h = fakeCtx();
  const out = await approveFrozenWave(h.ctx, frozen(h));
  assert.equal(out.state, 'approved');
  assert.deepEqual([out.preparation.complete, out.preparation.items, out.preparation.prepared, out.preparation.refused.length], [true, 1, 1, 0]);
  assert.equal(h.prepared.length, 1, 'one job prepared by the approval itself');
  // Approval passes the canonical prep_ key into prepareWaveItem; the job store then keys the frozen spec itself
  // (waveJobKey, audit B6), so the recorded prepare carries that one key whoever prepared it.
  assert.equal(h.prepared[0].idempotency_key, waveJobKey(WAVE, CAST.key, h.prepared[0].spec));
  assert.equal(prepareKey(WAVE, 'character_julie:cast_turnaround'), ('prep_' + WAVE + '_character_julie:cast_turnaround').replace(/[^a-z0-9_]/gi, '_').slice(0, 100), 'the Studio\'s key (server.mjs prepareWaveItems)');
  assert.equal(h.prepared[0].spec.provider, 'higgsfield');
});

// Owner decision (D2): the account's selection is the default; a provider the person names on approve overrides it for every prepared item.
test('approve carries a named provider into the server-side preparation, both ways; with none named the account selection decides', async () => {
  const run = async (account, provider) => {
    const h = fakeCtx();
    h.ctx.repo.accountProvider = async () => account;
    h.ctx.providers = { ...h.ctx.providers, list: async () => ({ connections: [{ provider: 'higgsfield' }] }) };
    const out = await approveFrozenWave(h.ctx, { ...frozen(h), ...(provider ? { provider } : {}) });
    assert.deepEqual([out.state, out.preparation.prepared, out.preparation.refused.length], ['approved', 1, 0], JSON.stringify(out.preparation.refused));
    return h.prepared[0].spec.native ? 'hosted' : 'connected:' + h.prepared[0].spec.provider;
  };
  assert.equal(await run('higgsfield', 'morpheus_wallet'), 'hosted', 'account Higgsfield, approve names the Wallet: hosted routes');
  assert.equal(await run('wallet', 'higgsfield'), 'connected:higgsfield', 'account Wallet, approve names Higgsfield: the connected account');
  assert.equal(await run('higgsfield'), 'connected:higgsfield', 'none named: the account selection');
  assert.equal(await run('wallet'), 'hosted');
  assert.equal(approveWaveInput.parse({ ...frozen(fakeCtx()), provider: 'morpheus_wallet' }).provider, 'morpheus_wallet');
  assert.throws(() => approveWaveInput.parse({ ...frozen(fakeCtx()), provider: 'stripe' }));
});

test('confirm (person answered) runs the same prepare path after the one-use grant is consumed', async () => {
  const h = fakeCtx();
  const out = await confirmConversationWave(h.ctx, { ...frozen(h), presentation_id: 'approval_' + 'b'.repeat(64) + '.' + 'c'.repeat(24) });
  assert.equal(out.state, 'approved');
  assert.deepEqual([out.preparation.prepared, h.prepared.length], [1, 1]);
});

test('a refused item is reported and logged; the approval stands; a wave that is not approved prepares nothing', async () => {
  const h = fakeCtx({ failOn: 'cast_turnaround' });
  const out = await approveFrozenWave(h.ctx, frozen(h));
  assert.equal(out.state, 'approved');
  assert.deepEqual(out.preparation.refused.map(r => [r.item, r.error]), [[CAST.key, 'preset_field_missing']]);
  assert.equal(h.logs.some(e => e.event === 'wave_item_prepare_failed' && e.item === CAST.key), true);
  const pending = fakeCtx();
  const r = await prepareApprovedWave(pending.ctx, pending.wave());
  assert.equal(r.refused[0].error, 'WAVE_NOT_APPROVED');
  assert.equal(pending.prepared.length, 0);
});

test('approved preparation exposes active status and preserves the original typed world failure code', async () => {
  let markStarted;
  let unblock;
  const started = new Promise(resolve => { markStarted = resolve; });
  const gate = new Promise(resolve => { unblock = resolve; });
  const failure = Object.assign(new Error('No clean world after 14 rounds.'), {
    code: 'world_not_made',
    details: { phase: 'world_apply', terminal_reason: 'lint_exhausted', rounds: 14, lint_rounds: 14,
      last_lint: { round: 14, candidate_sha256: 'a'.repeat(64), diagnostic: 'Lint Status: 1 Errors; codes: PHYSICAL_OVERLAP' } },
  });
  const h = fakeCtx({ failOn: 'cast_turnaround', failError: failure, prepareWait: async () => { markStarted(); await gate; } });
  const scope = { owner: OWNER, project_id: P, workspace_id: WS, wave_id: WAVE };
  const pending = approveFrozenWave(h.ctx, frozen(h));
  await started;
  const active = readWavePreparation(scope);
  assert.deepEqual([active.state, active.source, active.durable, active.completed], ['running', 'process_local', false, 0]);
  assert.deepEqual(active.active_item, { key: CAST.key, route: CAST.route, phase: 'prepare_wave_item' });
  unblock();
  const approved = await pending;
  assert.equal(approved.preparation.refused[0].error, failure.message, 'the established response message remains intact');
  assert.equal(approved.preparation.refused[0].code, failure.code, 'the typed code is preserved separately');
  const done = readWavePreparation(scope);
  assert.deepEqual([done.state, done.completed, done.refused, done.active_item], ['complete', 1, 1, null]);
  assert.equal(done.refused_items[0].code, 'world_not_made');
  assert.equal(done.refused_items[0].reason, 'SpatialLang lint rejected every candidate through the world build rounds.');
  assert.deepEqual(done.refused_items[0].details.last_lint, { ...failure.details.last_lint, diagnostic_truncated: false });
});

test('the story-confirmation gate for the references wave is enforced by the service for the connector too', async t => {
  const w = await wired(t);
  w.sa.require(users[0], PROJECT, WS, [{ node: 'character_julie', slot: 'cast_turnaround', kind: 'cast' }]);
  w.sa.state.graph = { style_ref: 'media_style_0001', story_confirmed: false };
  // The story confirmation is advisory: the wave is still frozen, and it says what is still open.
  const advised = await w.native('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'references', idempotency_key: 'parity-gate-0001' });
  assert.equal(advised.status, 200);
  assert.deepEqual(advised.body.data.readiness, { ready: false, codes: ['story_not_confirmed'] });
  assert.match(JSON.stringify(advised.body), /story_not_confirmed/);
  const all = await w.native('generate_all', { project_id: PROJECT, workspace_id: WS, idempotency_key: 'parity-gate-0002' });
  assert.equal(all.status, 200);
  assert.match(JSON.stringify(all.body), /story_not_confirmed/);
});

const SWEEP_TOOLS = ['unlink_node_media', 'prepare_wave_item', 'retry_failed_image_job', 'link_stored_result'];
test('unlink_node_media, prepare_wave_item, retry_failed_image_job and link_stored_result are served and run their real handlers for the caller', async t => {
  const w = await wired(t);
  for (const n of SWEEP_TOOLS) assert.ok(NATIVE_MEDIA_TOOLS.includes(n), n);
  const served = (await w.catalog(ALL)).map(x => x.name);
  for (const n of SWEEP_TOOLS) assert.ok(served.includes(n), 'served: ' + n);
  assert.ok(!(await w.catalog(READ)).some(x => SWEEP_TOOLS.includes(x.name)), 'a read-only grant sees none of them');
  // unlink: link one picture, unlink it by link_id; a read-only grant cannot.
  const pic = await readyMedia(w.s.db, { key: 'sweep-unlink' });
  const linked = await w.native('link_node_media', { project_id: PROJECT, node: 'character_julie', media_id: pic.media_id, role: 'reference', idempotency_key: 'sweep-link-0001' });
  assert.equal(linked.status, 200, JSON.stringify(linked.body));
  const links = (await w.s.repo.media(users[0], 'node_links', { project_id: PROJECT, node: 'character_julie' })).links;
  const un = await w.native('unlink_node_media', { project_id: PROJECT, link_id: links[0].link_id, idempotency_key: 'sweep-unlink-01' });
  assert.equal(un.status, 200, JSON.stringify(un.body));
  assert.equal((await w.s.repo.media(users[0], 'node_links', { project_id: PROJECT, node: 'character_julie' })).links.length, 0);
  assert.equal((await w.native('unlink_node_media', { project_id: PROJECT, link_id: links[0].link_id, idempotency_key: 'sweep-unlink-02' }, READ)).status, 403);
  // The other three answer for the caller's own records: a plain domain refusal, never a Studio-only failure.
  const noWave = await w.native('prepare_wave_item', { project_id: PROJECT, wave_id: 'wave_' + '0'.repeat(32), item: 'cast_turnaround_x', idempotency_key: 'sweep-item-0001' });
  assert.ok([403, 404].includes(noWave.status), JSON.stringify(noWave.body));
  const job = await w.s.repo.execution(users[0], 'prepare', { project_id: PROJECT, idempotency_key: 'sweep-job-0001', spec: { provider: 'higgsfield', route: 'style_transfer', tool: 'generate_image', arguments: { params: { model: 'nano_banana_2_1', prompt: 'x' } }, schema_hash: 'a'.repeat(64) } });
  const retry = await w.native('retry_failed_image_job', { project_id: PROJECT, job_id: job.job_id });
  assert.equal(retry.status, 409);
  assert.match(JSON.stringify(retry.body), /manual_retry_unavailable/);
  const stored = await w.native('link_stored_result', { project_id: PROJECT, job_id: job.job_id, idempotency_key: 'sweep-store-0001' });
  assert.equal(stored.status, 409);
  assert.match(JSON.stringify(stored.body), /job_not_ingested/);
});

// An agent approves ONE prepared card-route job (cast_edit, studio_image) through approve_wave {job_id}: the same approval code as the card press.
test('approve_wave {job_id}: an agent approves a native cast_edit and a studio_image once, with the price; other routes, workspaces and people are refused', async t => {
  const w = await wired(t);
  const prep = async (route, key) => {
    const r = await w.native('prepare_provider_job', { project_id: PROJECT, route, prompt: 'A small change.', idempotency_key: key });
    assert.equal(r.status, 200, JSON.stringify(r.body));
    return r.body.meta?.['mw/execution'] ?? r.body._meta?.['mw/execution'] ?? r.body.data;
  };
  // No provider argument: the native route, server keys, exactly as a wave item.
  const edit = await prep('cast_edit', 'sweep-edit-0001');
  const image = await prep('studio_image', 'sweep-image-0001');
  for (const j of [edit, image]) assert.deepEqual([j.state, j.spec.native?.engine], ['prepared', 'replicate']);
  const approve = body => w.post('/internal/approve_wave', body);
  const body = j => ({ project_id: PROJECT, job_id: j.job_id, manifest_hash: j.manifest_hash, expected_version: j.version });
  // Wrong hash / unknown shape: nothing approved.
  assert.equal((await approve({ ...body(edit), manifest_hash: 'f'.repeat(64) })).status, 409);
  assert.equal((await approve({ ...body(edit), extra: 1 })).status, 400);
  assert.equal((await w.s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: edit.job_id })).state, 'prepared');
  const ok = await approve(body(edit));
  assert.equal(ok.status, 200);
  const done = await ok.json();
  assert.deepEqual([done.job_id, done.route, done.status], [edit.job_id, 'cast_edit', 'approved']);
  assert.deepEqual(done.price, { estimate_credits: 1.5, unit: 'credits' });
  assert.equal(done.credits, 1.5);
  assert.match(done.summary, /^Job \S+ on route cast_edit is approved \(1\.5 credits\)/);
  const img = await (await approve(body(image))).json();
  assert.deepEqual([img.route, img.status, img.credits], ['studio_image', 'approved', 1.5]);
  // A repeat of the same approval answers the same approval.
  assert.equal((await approve(body(edit))).status, 200);
  // Another route is refused with a code and a plain reason; a workspace job too; another person's job is not found.
  const spec = route => ({ provider: 'higgsfield', route, tool: 'generate_image', arguments: { params: { model: 'nano_banana_2_1', prompt: 'x' } }, schema_hash: 'a'.repeat(64) });
  const other = await w.s.repo.execution(users[0], 'prepare', { project_id: PROJECT, idempotency_key: 'sweep-other-0001', spec: spec('style_transfer') });
  const inWs = await w.s.repo.execution(users[0], 'prepare', { project_id: PROJECT, idempotency_key: 'sweep-ws-000001', workspace_id: WS, spec: spec('studio_image') });
  for (const j of [other, inWs]) {
    const r = await approve(body(j));
    const b = await r.json();
    assert.equal(r.status, 409);
    assert.equal(b.code, 'route_not_card_job');
    assert.match(b.message, /cannot approve by job id/);
    assert.equal((await w.s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: j.job_id })).state, 'prepared');
  }
  const mine = await prep('cast_edit', 'sweep-edit-0002');
  assert.equal((await w.post('/internal/approve_wave', body(mine), { user: users[1] })).status, 404);
  // The wave form is unchanged: a wave id still needs its wave binding.
  assert.ok((await approve({ project_id: PROJECT, workspace_id: WS, wave_id: 'wave_' + '0'.repeat(32), manifest_hash: 'a'.repeat(64), expected_version: 1 })).status >= 400);
});
