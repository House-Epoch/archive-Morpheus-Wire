import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { media, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { CAST_TEMPLATE } from '../src/core/compose/cast-template.js';
import { collectProviderJob, prepareProviderJob, prepareWithKey, providerErrorOf, readProviderJob, STITCHED_STYLE_SLOT } from '../src/core/execution/jobs.js';
import { blockedBy, reviewResults, submitReview } from '../src/core/execution/review.js';
import { tagLinkFor } from '../src/core/execution/links.js';
import { manifestLineOf, momentsOf } from '../src/core/execution/spatial-scene.js';
import { waveItems } from '../src/core/execution/waves.js';
import { mediaTools } from '../src/core/tools/media.js';

// The first live end-to-end run (project_3f10198531934620a145891eebd41269, 2026-11-11 09:50-10:15 UTC), one test per finding.

const WS = 'workspace_trailer';
const job = n => 'job_' + String(n).repeat(32).slice(0, 32);
const PRED = 'pred0failed0001';

// ------------------------------------------------------------------ item 1: the provider's own reason reaches the job and the flag
function failedCtx(error) {
  const jobs = new Map();
  const flags = [];
  const spec = { kind: 'morpheus.provider_request/v2', provider: 'higgsfield', route: 'board_frame', tool: 'generate_image', dispatch: 'replicate', arguments: { params: { model: 'nano_banana_2_1', prompt: 'x' } }, association: { node: 'time_point_0001', role: 'board' } };
  jobs.set(job(1), { job_id: job(1), project_id: PROJECT, state: 'response_received', version: 3, spec, outputs: [], inputs_bound: [],
    response: { structuredContent: { job_id: PRED, provider: 'replicate', status: 'starting' }, content: [{ type: 'text', text: JSON.stringify({ job_id: PRED }) }] } });
  const ctx = { owner: users[0], config: {},
    replicate: { statuses: async ids => ids.map(id => ({ job_id: id, state: 'failed', status: 'failed', metrics: null, error })) },
    repo: { execution: async (owner, action, p) => {
      const j = jobs.get(p.job_id);
      if (action === 'read') return j;
      if (action === 'ingest_fail') { Object.assign(j, { state: 'provider_failed', error_code: p.error_code, version: j.version + 1 }); return j; }
      throw new Error('unexpected ' + action);
    } },
    storyAtom: { raiseFlag: async (owner, f) => { flags.push(f); } } };
  return { ctx, flags };
}
const REPLICATE_ERROR = "Prediction failed: Async prediction failed: RefreshError: ('invalid_grant: Invalid JWT Signature.', {'error': 'invalid_grant'})";

test('item 1: a failed prediction carries the provider\'s own reason into the collect result, the job read and the flag, with what to do next', async () => {
  const { ctx, flags } = failedCtx(REPLICATE_ERROR);
  const out = await collectProviderJob(ctx, { project_id: PROJECT, job_id: job(1) });
  assert.equal(out.data.state, 'provider_failed');
  assert.equal(out.data.error_code, 'provider_job_failed');
  assert.deepEqual(out.data.provider_error, { provider_job_id: PRED, status: 'failed', message: REPLICATE_ERROR.slice(0, 300) });
  assert.equal(out.data.provider_reported_error, true);
  assert.match(out.data.next, /prepare_wave_item/);
  assert.match(out.data.next, /gpt_image_2_5/, 'board_frame names its fallback');
  assert.equal(flags.length, 1);
  assert.match(flags[0].message, /invalid_grant: Invalid JWT Signature/);
  assert.match(flags[0].message, /prepare_wave_item/);
  // A later read asks the provider again (a read, never a submission) and shows the same reason.
  const read = await readProviderJob(ctx, { project_id: PROJECT, job_id: job(1) });
  assert.match(read.data.provider_error.message, /invalid_grant/);
  assert.equal(read.data.provider_reported_error, true);
  assert.deepEqual(providerErrorOf([{ job_id: 'a', state: 'done' }]), null);
});

// ------------------------------------------------------------------ item 9: a failed job is retried as a new attempt
test('item 9: preparing a wave item whose job already failed makes a new attempt, and a repeat lands on that same attempt', async () => {
  const store = new Map();
  let n = 0;
  const prepare = async key => {
    if (!store.has(key)) store.set(key, { job_id: job(++n), state: n === 1 ? 'provider_failed' : 'approved' });
    return store.get(key);
  };
  const first = await prepareWithKey(prepare, 'prep_wave_item_hash', true);
  assert.equal(first.state, 'approved');
  assert.notEqual(first.job_id, job(1));
  const again = await prepareWithKey(prepare, 'prep_wave_item_hash', true);
  assert.equal(again.job_id, first.job_id, 'idempotent: the same new attempt');
  assert.equal(store.size, 2);
  // Outside a wave the caller's key decides, as before.
  assert.equal((await prepareWithKey(prepare, 'prep_wave_item_hash', false)).state, 'provider_failed');
});

// ------------------------------------------------------------------ item 4: a child of a failed parent settles as blocked
function waveCtx() {
  const jobs = new Map();
  const put = (id, item_key, state, spec, extra = {}) => jobs.set(id, { job_id: id, project_id: PROJECT, item_key, state, version: 2, spec, outputs: [], inputs_bound: [], ...extra });
  put(job(1), 'character_mara:cast_turnaround', 'provider_failed', { route: 'cast_turnaround', association: { node: 'character_mara', role: 'sheet', slot: 'cast_turnaround' } }, { error_code: 'provider_job_failed' });
  put(job(2), 'wardrobe_mara:wardrobe', 'approved', { route: 'wardrobe', association: { node: 'wardrobe_mara', role: 'state', slot: 'wardrobe' },
    waiting_parent: { missing: [{ step: 'identity', node: 'character_mara', slot: 'cast_turnaround' }] } });
  put(job(3), 'location_dock:location_icon', 'ingested', { route: 'location_icon', association: { node: 'location_dock', role: 'icon', slot: 'location_icon' } }, { outputs: [{ status: 'ready', media_id: 'media_' + 'a'.repeat(32) }] });
  const wave = { wave_id: 'wave_' + '1'.repeat(32), project_id: PROJECT, workspace_id: WS, wave: 'references', state: 'approved', items: [],
    jobs: [...jobs.values()].map(j => ({ job_id: j.job_id, item_key: j.item_key, state: j.state })) };
  const calls = [];
  const ctx = { owner: users[0], config: {},
    repo: {
      wave: async (owner, action, p) => {
        calls.push(action);
        if (action === 'read') return wave;
        if (action === 'review_read') return { decisions: [] };
        if (action === 'review_record' || action === 'storyboard_approve') return {};
        if (action === 'request') return { wave_id: 'wave_' + '2'.repeat(32), items: p.items, estimate_credits: 0 };
        throw new Error('unexpected wave ' + action);
      },
      execution: async (owner, action, p) => {
        calls.push(action);
        if (action === 'read') return jobs.get(p.job_id);
        if (action === 'cancel') { jobs.get(p.job_id).state = 'cancelled'; return jobs.get(p.job_id); }
        throw new Error('unexpected ' + action);
      },
      media: async (owner, action) => (action === 'node_links' ? { links: [] } : {}),
    },
    storyAtom: { graphFields: async () => ({ style_ref: 'media_' + 's'.repeat(32), story_confirmed: true }) } };
  return { ctx, wave, jobs, calls };
}

test('item 4: a wave whose child waits on a failed parent can be reviewed: the child is a blocked row with the reason, and the review settles it', async () => {
  const { ctx, wave, jobs } = waveCtx();
  const b = await blockedBy(ctx, PROJECT, wave, jobs.get(job(2)));
  assert.deepEqual([b.reason, b.node, b.parent_job_id, b.parent_error], ['parent_failed', 'character_mara', job(1), 'provider_job_failed']);
  const r = await reviewResults(ctx, { project_id: PROJECT, wave_id: wave.wave_id });
  const row = r.rows.find(x => x.job_id === job(2));
  assert.deepEqual([row.checks, row.state, row.flags], ['blocked', 'blocked', ['parent_failed']]);
  assert.match(row.blocked_by.message, /character_mara, which failed/);
  // The parent and its blocked child are redone together; the blocked job (never run, nothing spent) is cancelled so nothing waits on it.
  const out = await submitReview(ctx, { project_id: PROJECT, wave_id: wave.wave_id, decisions: [{ item: job(1), decision: 'redo' }, { item: job(2), decision: 'redo' }, { item: job(3), decision: 'keep' }] });
  assert.deepEqual(out.redo.items.map(i => i.route).sort(), ['cast_turnaround', 'wardrobe']);
  assert.equal(jobs.get(job(2)).state, 'cancelled');
});

test('item 4: a child whose parent is still running keeps the wave open, and every call answers the same way', async () => {
  const { ctx, wave, jobs } = waveCtx();
  jobs.get(job(1)).state = 'dispatching';
  wave.jobs[0].state = 'dispatching';
  for (let i = 0; i < 2; i++) {
    await assert.rejects(reviewResults(ctx, { project_id: PROJECT, wave_id: wave.wave_id }), err => err.message === 'wave_not_finished' && err.details.open_jobs === 2);
  }
});

// ------------------------------------------------------------------ item 10: the output wave's readiness says what clips wait for
test('item 10: an output wave whose boards are not approved is not ready, and names each board', async () => {
  const ctx = { owner: users[0], config: { routesNotReady: new Set() },
    storyAtom: { requiredMedia: async () => [{ node: 'time_point_0001', slot: 'clip', kind: 'clip', time_point: 'time_point_0001', time_points: ['time_point_0001'] }],
      boardInputs: async () => ({ node: 'time_point_0001', time_points: [{ time_point: 'time_point_0001' }], workspace_aspect_ratio_supported: true, workspace_aspect_ratio: '16:9' }) },
    repo: { wave: async (owner, action) => (action === 'storyboard_read' ? { approved: false } : { waves: [] }) } };
  const out = await waveItems(ctx, PROJECT, WS, 'output');
  assert.deepEqual(out.warnings.map(w => [w.code, w.board]), [['storyboard_not_approved', 'time_point_0001']]);
  const approved = { ...ctx, repo: { wave: async (owner, action) => (action === 'storyboard_read' ? { approved: true } : { waves: [] }) } };
  assert.equal(out.items.length, 1, 'the wave is still frozen: readiness is advisory');
  assert.deepEqual((await waveItems(approved, PROJECT, WS, 'output')).warnings, []);
});

// ------------------------------------------------------------------ item 3: the account's selected provider is readable
test('item 3: list_media_providers says which provider jobs run on: the account selection, else the Wallet', async () => {
  const tool = mediaTools.find(t => t.name === 'list_media_providers');
  const base = { owner: users[0], config: { homepage: 'https://home.test' }, providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), check: async () => ({ tools: ['generate_image'] }) } };
  const picked = await tool.run({ ...base, repo: { accountProvider: async () => 'higgsfield' } });
  assert.deepEqual([picked.data.selected_provider, picked.data.selected_in_account], ['higgsfield', true]);
  assert.match(picked.summary, /Jobs run on higgsfield \(selected in the account\)/);
  const none = await tool.run({ ...base, repo: { accountProvider: async () => null } });
  assert.deepEqual([none.data.selected_provider, none.data.selected_in_account], ['morpheus_wallet', false]);
});

// ------------------------------------------------------------------ item 12: staging gets the frame manifest
test('item 12: each staged moment carries its frame manifest: who is in view, where they stand and face, the props, the camera', () => {
  const bi = { cast: [{ node: 'character_mara', name: 'Mara Okafor' }, { node: 'character_tobias', name: 'Tobias Reed' }],
    time_points: [{ time_point: 'time_point_0006', action: 'Tobias nods and holds out a folded letter.', staging: 'Medium shot.',
      frame_manifest: { visible: [{ node: 'character_mara', screen_position: 'left', facing: 'character_tobias' }, { node: 'character_tobias', screen_position: 'right', action: 'extending a folded letter' }],
        props_visible: [{ name: 'folded letter' }], camera: { shot: 'medium', angle: 'eye level' } } }] };
  const line = manifestLineOf(bi, bi.time_points[0]);
  assert.equal(line, 'In view: Mara Okafor (left, facing tobias); Tobias Reed (right, extending a folded letter). Props in view: folded letter. Camera: medium, eye level.');
  assert.equal(momentsOf(bi)[0].staging, 'Medium shot. ' + line);
  assert.equal(manifestLineOf(bi, { time_point: 'x' }), null);
});

// ------------------------------------------------------------------ owner ruling: the style reference, one picture or several
async function wired(t) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  let n = 0;
  const put = async bytes => {
    const m = await media(s.db, 'reserve_media_upload', { project_id: PROJECT, filename: 'image.png', mime_type: 'image/png', size: bytes.length, idempotency_key: 'put-' + (++n) + '-' + Date.now() });
    await s.repo.store(m.object_path, bytes, 'image/png');
    await media(s.db, 'finalize_media_upload', { project_id: PROJECT, media_id: m.media_id, idempotency_key: 'fin-' + n + '-' + Date.now() });
    return m.media_id;
  };
  return { sa, s, put, call: (name, args) => s.call(name, args, { client: 'chatgpt' }) };
}
const solid = (w, h, color) => sharp({ create: { width: w, height: h, channels: 3, background: color } }).png().toBuffer();

test('owner ruling: several pictures linked as the style reference go into a cast sheet as ONE stitched sheet carrying the STYLE REFERENCE band', async t => {
  const { s, put } = await wired(t);
  const STYLE_NODE = 'media_style_the_look', TEMPLATE = 'media_' + 't'.repeat(32);
  const a = await put(await solid(640, 480, '#335577')), b = await put(await solid(640, 480, '#aa6633'));
  for (const [m, slot] of [[a, 'style_reference'], [b, 'style_reference_2']]) {
    await media(s.db, 'node_link', { project_id: PROJECT, node: STYLE_NODE, media_id: m, role: 'style_ref', slot, workspace_id: WS, idempotency_key: 'style-' + slot });
  }
  const prepared = [];
  const TOOL = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: { prompt: { type: 'string' }, model: { type: 'string' }, aspect_ratio: { type: 'string' }, medias: { type: 'array' } } } } } };
  const ctx = { owner: users[0], config: {},
    providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (p, o, fn) => fn({ tools: async () => [TOOL] }) },
    repo: { ...s.repo,
      execution: async (owner, action, p) => { prepared.push(p); return { job_id: job(prepared.length), project_id: PROJECT, state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] }; },
      media: async (owner, action, p) => {
        if (action === 'reserve_media_upload' && p.filename?.includes('template')) return { media_id: TEMPLATE, status: 'ready', object_path: 'service/' + TEMPLATE };
        if (action === 'media_capability' && p.media_id === TEMPLATE) return { status: 'ready', media_id: TEMPLATE, sha256: CAST_TEMPLATE.sha256 };
        return s.repo.media(owner, action, p);
      } },
    storyAtom: { graphFields: async () => ({ style_ref: a, media_style: STYLE_NODE }), requiredMedia: async () => [], linkMedia: async () => ({ delivered: false, held: false }) } };
  const prep = key => ({ project_id: PROJECT, workspace_id: WS, idempotency_key: key, provider: 'higgsfield', route: 'cast_turnaround', prompt_field: 'params.prompt',
    arguments: { params: {} }, node: 'character_mara', graph: { name: 'Mara' } });
  await prepareProviderJob(ctx, prep('stitch-0001'));
  const style = prepared[0].spec.inputs.at(-1);
  assert.ok(![a, b].includes(style.media_id), 'not either single picture: the stitched sheet');
  assert.equal(style.node, STYLE_NODE);
  const row = await s.repo.media(users[0], 'media_capability', { project_id: PROJECT, media_id: style.media_id });
  const meta = await sharp(await s.repo.download(row.object_path)).metadata();
  assert.deepEqual([meta.width, meta.height], [1920, 1080], 'two pictures side by side on the style sheet');
  const linked = (await media(s.db, 'node_links', { project_id: PROJECT, node: STYLE_NODE })).links.find(l => l.media_id === style.media_id);
  assert.deepEqual([linked.role, linked.slot], ['style_ref', STITCHED_STYLE_SLOT]);
  assert.equal((await tagLinkFor(ctx, PROJECT, STYLE_NODE, style.media_id)).role, 'style_ref', 'it is sent as its banded STYLE REFERENCE copy');
  // The same pictures give the same sheet.
  await prepareProviderJob(ctx, prep('stitch-0002'));
  assert.equal(prepared[1].spec.inputs.at(-1).media_id, style.media_id);
});

// ------------------------------------------------------------------ Graph Fix Lead: the documented style_ref and cover links take a workspace id
test('link_node_media takes the workspace id as node for roles style_ref and cover (the documented style and cover paths)', async t => {
  const { s, put, call } = await wired(t);
  const ok = r => { assert.equal(r.isError, undefined, r.content?.[0]?.text); return r._meta['mw/payload']; };
  const style = await put(await solid(512, 512, '#556677')), cover = await put(await solid(800, 1200, '#221100'));
  ok(await call('link_node_media', { project_id: PROJECT, node: WS, media_id: style, role: 'style_ref', idempotency_key: 'ws-style-0001' }));
  ok(await call('link_node_media', { project_id: PROJECT, node: WS, media_id: cover, role: 'cover', idempotency_key: 'ws-cover-0001' }));
  const links = (await media(s.db, 'node_links', { project_id: PROJECT, node: WS })).links;
  assert.ok(links.some(l => l.media_id === style && l.role === 'style_ref'));
  assert.ok(links.some(l => l.media_id === cover && l.role === 'cover'));
});
