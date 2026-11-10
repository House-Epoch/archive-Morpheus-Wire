import test from 'node:test';
import assert from 'node:assert/strict';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { media, readyMedia, users, PROJECT } from './helpers.js';
import { priceSlot } from '../src/core/execution/waves.js';
import { beginWavePreparation, startWavePreparationItem, finishWavePreparationItem, completeWavePreparation, readWavePreparation } from '../src/core/execution/wave-preparation-status.js';
import { CLIP_MAX_SECONDS, PRICE_TABLE, ROUTES, SECONDS_PER_TIME_POINT, SEEDANCE_MAX_SECONDS, clipSeconds, clipResolutionOf, setClipResolution } from '../src/core/execution/routes.js';

const WS = 'workspace_trailer';
const ok = r => { assert.equal(r.isError, undefined, r.content?.[0]?.text); return r; };
async function wired(t, env = {}) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  // An inline-app surface, so results carry their full payload in _meta (mw/payload).
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token, ...env } }); t.after(s.close);
  const call = s.call; s.call = (name, args) => call(name, args, { client: 'chatgpt' });
  sa.state.tokens.set(s.token, { user_id: users[0] });
  // The APPROVE widget's press: Story Atom mints the one-time press for this body and hands both over (press contract).
  const internal = (path, body, user = users[0]) => fetch(s.url + path, { method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + sa.token, 'x-user-id': user }, body: JSON.stringify(sa.press(user, 'approve', body)) });
  return { sa, s, internal };
}
const payload = r => r._meta['mw/payload'];

test('one time point is 8 s; a clip is at most 4 time points capped at the Seedance 30 s limit; unknown length is the maximum (Nik 2026-10-31)', () => {
  assert.deepEqual([SECONDS_PER_TIME_POINT, SEEDANCE_MAX_SECONDS, CLIP_MAX_SECONDS], [8, 30, 30]);
  assert.deepEqual([clipSeconds(1), clipSeconds(2), clipSeconds(3), clipSeconds(4), clipSeconds(9), clipSeconds(0), clipSeconds(undefined)], [8, 16, 24, 30, 30, 30, 30]);
});

test('route table prices: Nano Banana 1k at 1.5, character sheets 2k at 2, board frames 1k at 1.5, a clip by its time points (extension added only when clip_extend is enabled)', () => {
  // The table prices Seedance at 480p only: this test reads those prices with the clip resolution set to 480p (the default is 720p, unpriced).
  const resolution = clipResolutionOf();
  setClipResolution('480p');
  try {
  const price = (slot, extra = {}, opts = {}) => priceSlot(WS, { node: 'character_julie', slot, kind: 'cast', ...extra }, opts);
  assert.deepEqual([price('cast_turnaround').model, price('cast_turnaround').credits, price('cast_turnaround').params.thinking_level], ['nano_banana_2_1', 2, 'high']);
  assert.deepEqual([price('prop_grid').model, price('prop_grid').credits], ['nano_banana_2_1', 1.5]);
  assert.deepEqual([price('cast_state').model, price('cast_state').credits, price('cast_state').fallback], ['nano_banana_2_1', 2, 'gpt_image_2_5']);
  assert.equal(price('cast_state').fallback_params.quality, 'high');
  assert.equal(price('storyboard'), null, 'the grid route is deleted (Phase 5): a board is never priced as a board');
  assert.deepEqual([price('board_frame').model, price('board_frame').credits], ['nano_banana_2_1', 1.5]);
  assert.deepEqual([price('comic_page').model, price('comic_page').params.resolution, price('comic_page').params.aspect_ratio, price('comic_page').credits, price('comic_page').fallback], ['nano_banana_2_1', '1k', '2:3', 1.5, 'gpt_image_2_5']);
  const clip = price('clip', { node: 'board_0001', time_points: ['time_point_0001', 'time_point_0002', 'time_point_0003'] });
  assert.deepEqual([clip.model, clip.params.mode, clip.params.resolution, clip.params.generate_audio, clip.seconds, clip.extension_credits, clip.credits], ['seedance_2_5', 'omni_reference', '480p', true, 24, undefined, 72]);
  const clip16 = price('clip', { node: 'board_0001', time_points: ['time_point_0001', 'time_point_0002'] });
  assert.deepEqual([clip16.seconds, clip16.extension_credits, clip16.credits], [16, undefined, 48]);
  const clipWithExtend = price('clip', { node: 'board_0001', time_points: ['time_point_0001', 'time_point_0002', 'time_point_0003'] }, { extendEnabled: true });
  assert.deepEqual([clipWithExtend.seconds, clipWithExtend.extension_credits, clipWithExtend.credits], [24, 9, 81]);
  assert.equal(price('clip', { node: 'board_0001' }).seconds, 30, 'an unknown length prices the 30 s maximum');
  assert.equal(price('clip', { node: 'board_0001', time_points: ['time_point_0001'] }).seconds, 8, 'one time point is 8 s');
  assert.equal(price('clip', { node: 'board_0001', time_points: Array(9).fill('time_point_0001') }).seconds, 30);
  assert.equal(clip.max_jobs, 2, 'the clip and its one automatic dialogue extension');
  assert.equal(price('voiceover').credits, 0.15);
  assert.equal(price('media_style_sample'), null);
  // Every route has a price; no old model names remain in the table.
  for (const name of Object.keys(ROUTES)) if (ROUTES[name].wave) assert.ok(price(name, { node: 'board_0001' }).credits > 0, name);
  assert.deepEqual([...new Set(PRICE_TABLE.entries.map(e => e.model))].sort(), ['gpt_image_2_5', 'gpt_image_2_5_openai', 'nano_banana_2_1', 'seedance_2_5', 'seedream_5_flash', 'text2speech_v2']);
  assert.deepEqual([price('cast_cells').model, price('cast_cells').credits], ['gpt_image_2_5_openai', 0.7]);
  assert.deepEqual(price('cast_turnaround').cost_info, { known: true, credits: 2, source: 'route_table' });
  } finally { setClipResolution(resolution); }
});

test('no price blocking: a clip at the default 720p has no table price and is priced as unknown information, never refused', () => {
  assert.equal(clipResolutionOf(), '720p');
  const clip = priceSlot(WS, { node: 'board_0001', slot: 'clip', kind: 'board', time_points: ['time_point_0001', 'time_point_0002'] }, { extendEnabled: true });
  assert.deepEqual([clip.params.resolution, clip.credits, clip.cost_info, clip.extension_credits], ['720p', 0, { known: false, reason: 'no_route_table_price', model: 'seedance_2_5' }, undefined]);
});

test('read_wave reports transient preparation for the exact owner and wave without changing the frozen manifest', async t => {
  const { sa, s } = await wired(t);
  sa.require(users[0], PROJECT, WS, [{ node: 'character_julie', slot: 'cast_turnaround', kind: 'cast' }]);
  const wave = payload(ok(await s.call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'references', idempotency_key: 'wave-status-0001' })));
  const frozen = { hash: wave.manifest_hash, items: wave.items };
  const scope = { owner: users[0], project_id: PROJECT, workspace_id: WS, wave_id: wave.wave_id };
  const progress = beginWavePreparation(scope, wave.items.length);
  startWavePreparationItem(progress, { key: wave.items[0].key, route: wave.items[0].route });
  const active = payload(ok(await s.call('read_wave', { project_id: PROJECT, workspace_id: WS, wave_id: wave.wave_id })));
  assert.deepEqual([active.preparation.state, active.preparation.source, active.preparation.durable], ['running', 'process_local', false]);
  assert.deepEqual(active.preparation.active_item, { key: wave.items[0].key, route: wave.items[0].route, phase: 'prepare_wave_item' });
  assert.deepEqual([active.manifest_hash, active.items], [frozen.hash, frozen.items]);

  finishWavePreparationItem(progress, {
    item: wave.items[0].key, code: 'world_not_made', error: 'world_not_made',
    reason: 'SpatialLang lint rejected every candidate through the world build rounds.',
    details: { phase: 'world_apply', terminal_reason: 'lint_exhausted', reason: 'SpatialLang lint rejected every candidate through the world build rounds.',
      rounds: 14, lint_rounds: 14, last_lint: { round: 14, candidate_sha256: 'a'.repeat(64), diagnostic: 'Lint Status: 1 Errors; codes: OVERLAP', diagnostic_truncated: false, candidate: 'private_scene_blob' } },
  });
  completeWavePreparation(progress);
  const done = payload(ok(await s.call('read_wave', { project_id: PROJECT, wave_id: wave.wave_id })));
  assert.deepEqual([done.preparation.state, done.preparation.completed, done.preparation.prepared, done.preparation.refused], ['complete', 1, 0, 1]);
  assert.equal(done.preparation.active_item, null);
  assert.equal(done.preparation.refused_items[0].details.last_lint.round, 14);
  assert.match(done.preparation.refused_items[0].details.last_lint.diagnostic, /OVERLAP/);
  assert.doesNotMatch(JSON.stringify(done.preparation), /private_scene_blob/);
  assert.deepEqual([done.manifest_hash, done.items], [frozen.hash, frozen.items]);
  assert.equal(readWavePreparation({ ...scope, owner: users[1] }).state, 'unknown');
});

test('required_media of one workspace: estimate, APPROVE through Story Atom, then jobs admitted per item without a ceiling', async t => {
  const { sa, s, internal } = await wired(t);
  sa.require(users[0], PROJECT, WS, [
    { node: 'character_julie', slot: 'cast_turnaround', kind: 'cast' },
    { node: 'location_kitchen', slot: 'location_draft', kind: 'location' },
    { node: 'prop_locket', slot: 'prop_grid', kind: 'prop' },
    { node: 'board_0001', slot: 'storyboard', kind: 'board', time_points: ['time_point_0001'] },
    { node: 'character_julie', slot: 'mystery_slot', kind: 'cast' },
  ]);
  const est = payload(ok(await s.call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'references', idempotency_key: 'wave-cnt-0001' })));
  // A person's sheet is the cast_turnaround route (Nano Banana 2.1 2k, 2); the place draft and prop grid are provider routes too (1k, 1.5 each).
  assert.deepEqual(est.items.map(i => i.key), ['character_julie:cast_turnaround', 'location_kitchen:location_draft', 'prop_locket:prop_grid']);
  assert.equal(Number(est.estimate_credits), 5);
  assert.deepEqual(est.unrouted, [{ node: 'character_julie', slot: 'mystery_slot', reason: 'no_route' }]);
  assert.equal(est.ceiling_credits, undefined, 'no ceiling (01 rule 5)');
  const sbs = payload(ok(await s.call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'storyboards', idempotency_key: 'wave-cnt-0002' })));
  assert.deepEqual(sbs.items.map(i => i.key), ['board_0001:board_frame:time_point_0001']);
  const only = payload(ok(await s.call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'references', include: ['character_julie:'], idempotency_key: 'wave-cnt-0003' })));
  assert.deepEqual(only.items.map(i => i.key), ['character_julie:cast_turnaround']);
  // Story Atom was asked with the person's id and the shared service token.
  assert.ok(sa.state.calls.some(c => c.path === '/internal/required_media' && c.user === users[0] && c.body.workspace_id === WS));

  const req = payload(ok(await s.call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'references', idempotency_key: 'wave-req-0001' })));
  assert.match(req.wave_id, /^wave_[0-9a-f]{32}$/);
  assert.deepEqual([req.state, req.workspace_id, Number(req.estimate_credits)], ['pending_approval', WS, 5]);
  assert.deepEqual(Object.keys(req.approve).sort(), ['estimate_credits', 'expected_version', 'manifest_hash', 'project_id', 'wave_id', 'workspace_id']);
  const spec = (model = 'nano_banana_2_1') => ({ provider: 'higgsfield', route: 'location_draft', tool: 'generate_image', arguments: { params: { model, prompt: 'x', aspect_ratio: '16:9', thinking_level: 'high', resolution: '1k' } }, schema_hash: 'a'.repeat(64) });
  const prepare = (k, extra = {}) => s.repo.execution(users[0], 'prepare', { project_id: PROJECT, idempotency_key: k, wave_id: req.wave_id, item_key: 'location_kitchen:location_draft', spec: spec(), ...extra });
  await assert.rejects(prepare('wave-job-0000'), /WAVE_NOT_APPROVED/);
  // A chat yes is not approval: there is no MCP approval tool. The APPROVE press arrives from Story Atom.
  assert.equal((await internal('/internal/approve', req.approve, 'not-a-user')).status, 400);
  assert.equal((await fetch(s.url + '/internal/approve', { method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer wrong-token-0000000000000000000000000', 'x-user-id': users[0] }, body: JSON.stringify(req.approve) })).status, 401);
  assert.equal((await internal('/internal/approve', req.approve, users[1])).status, 404);
  const approved = await (await internal('/internal/approve', req.approve)).json();
  assert.equal(approved.state, 'approved');
  // Admitted at once, on the item's route and model; at most max_jobs that were not cancelled before dispatch.
  const j1 = await prepare('wave-job-0001');
  assert.deepEqual([j1.state, j1.workspace_id, j1.output_key], ['approved', WS, WS + ':location_kitchen_location_draft']);
  await assert.rejects(prepare('wave-job-0002', { spec: spec('soul_2') }), /WAVE_ITEM_MISMATCH/);
  await assert.rejects(prepare('wave-job-0003', { item_key: 'character_julie:prop_grid' }), /WAVE_ITEM_UNKNOWN/);
  const j2 = await prepare('wave-job-0004', { spec: { ...spec(), tool_description: 'retry' } });
  assert.equal(j2.state, 'approved');
  assert.equal((await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: j1.job_id })).state, 'cancelled', 'the newer request for the same output replaced the queued one');
  // j2 starts running; the item's second job (its one retry) is then admitted, and after that the item is used up.
  await s.repo.execution(users[0], 'claim', { project_id: PROJECT, job_id: j2.job_id, expected_version: j2.version });
  const j3 = await prepare('wave-job-0005', { spec: { ...spec(), tool_description: 'third' } });
  assert.equal(j3.state, 'approved');
  assert.equal((await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: j2.job_id })).state, 'dispatching', 'a running job is never cancelled');
  await assert.rejects(prepare('wave-job-0006', { spec: { ...spec(), tool_description: 'fourth' } }), /WAVE_ITEM_USED/);

  const read = payload(ok(await s.call('read_wave', { project_id: PROJECT, wave_id: req.wave_id })));
  assert.equal(read.state, 'approved');
  // A newer request for the same wave of the workspace replaces one still waiting.
  const w1 = payload(ok(await s.call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'storyboards', idempotency_key: 'wave-req-0002' })));
  const w2 = payload(ok(await s.call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'storyboards', idempotency_key: 'wave-req-0003' })));
  assert.equal(payload(ok(await s.call('read_wave', { project_id: PROJECT, wave_id: w1.wave_id }))).state, 'cancelled');
  assert.equal(payload(ok(await s.call('read_wave', { project_id: PROJECT, wave_id: w2.wave_id }))).state, 'pending_approval');
  const list = payload(ok(await s.call('read_wave', { project_id: PROJECT, workspace_id: WS })));
  assert.deepEqual(list.waves.map(w => w.wave).sort(), ['references', 'storyboards']);
  // Nothing missing: no wave.
  sa.require(users[0], PROJECT, 'workspace_empty', []);
  assert.equal(payload(ok(await s.call('request_wave_approval', { project_id: PROJECT, workspace_id: 'workspace_empty', wave: 'references', idempotency_key: 'wave-req-0004' }))).state, 'nothing_to_make');
  // Ids are Story Atom ids.
  assert.equal((await s.call('request_wave_approval', { project_id: PROJECT, workspace_id: 'Workspace 1', wave: 'references', idempotency_key: 'wave-cnt-0004' })).isError, true);
});

test('rebuild: the stale_set from Story Atom, priced by the route that made each item, marked stale here', async t => {
  const { sa, s } = await wired(t);
  const old = await readyMedia(s.db);
  await media(s.db, 'node_link', { project_id: PROJECT, media_id: old.media_id, node: 'character_julie', role: 'reference', slot: 'cast_turnaround', workspace_id: WS, idempotency_key: 'link-old-0001' });
  const frame = await readyMedia(s.db);
  await media(s.db, 'node_link', { project_id: PROJECT, media_id: frame.media_id, node: 'time_point_0001', role: 'frame', slot: 'storyboard', time_point: 'time_point_0001', workspace_id: WS, idempotency_key: 'link-frm-0001' });
  sa.staleFor(users[0], PROJECT, WS, [
    { node: 'character_julie', media_id: old.media_id, reason: 'hair changed' },
    { node: 'time_point_0001', media_id: frame.media_id, reason: 'character_julie changed' },
    { node: 'prop_unknown', media_id: 'media_' + '0'.repeat(32), reason: 'x' },
  ]);
  const est = payload(ok(await s.call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'rebuild', idempotency_key: 'wave-cnt-0005' })));
  assert.deepEqual(est.items.map(i => [i.key, i.route, i.credits, i.stale_media_id]), [
    ['character_julie:cast_turnaround', 'cast_turnaround', 2, old.media_id],
    ['time_point_0001:board_frame:time_point_0001', 'board_frame', 1.5, frame.media_id]]);
  assert.equal(est.unrouted.length, 1);
  const links = await media(s.db, 'node_links', { project_id: PROJECT, node: 'character_julie' });
  assert.deepEqual([links.links[0].is_stale, links.links[0].stale_reason], [true, 'hair changed']);
});

test('rebuild: stale storyboard frames (slot storyboard_frame) rebuild as their own frame items, one per stale frame', async t => {
  const { sa, s } = await wired(t);
  const TPS = ['time_point_0001', 'time_point_0002'];
  sa.state.boards = new Map([['time_point_0001', { node: 'time_point_0001', time_points: TPS.map(time_point => ({ time_point })), cast: [], props: [], location: null }]]);
  const stale = [];
  for (const [i, tp] of TPS.entries()) {
    const frame = await readyMedia(s.db);
    await media(s.db, 'node_link', { project_id: PROJECT, media_id: frame.media_id, node: tp, role: 'frame', slot: 'storyboard_frame', time_point: tp, workspace_id: WS,
      association_meta: { cell: i + 1, board_node: 'time_point_0001' }, idempotency_key: 'link-sbf-000' + i });
    stale.push({ node: tp, media_id: frame.media_id, reason: 'time of day changed' });
  }
  sa.staleFor(users[0], PROJECT, WS, stale);
  const est = payload(ok(await s.call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'rebuild', idempotency_key: 'wave-sbf-0001' })));
  assert.deepEqual(est.items.map(i => [i.key, i.route, i.time_points]), [['time_point_0001:board_frame:time_point_0001', 'board_frame', ['time_point_0001']], ['time_point_0001:board_frame:time_point_0002', 'board_frame', ['time_point_0002']]]);
  assert.equal(est.unrouted.length, 0);
});

test('Story Atom unreachable: wave requests fail plainly, nothing is invented; a new sign-in cannot be verified', async t => {
  const { sa, s } = await wired(t);
  ok(await s.call('service_status'));
  sa.down();
  // The token verified a moment ago is cached for a minute, so the call runs and reports Story Atom unreachable.
  const r = await s.call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'references', idempotency_key: 'wave-cnt-0006' });
  assert.equal(r.isError, true); assert.equal(r.structuredContent.code, 'story_atom_unavailable');
  const status = payload(ok(await s.call('service_status')));
  assert.equal(status.story_atom.state, 'reconnecting');
  // A token never seen before cannot be verified while Story Atom is down.
  const fresh = await s.rpc('tools/list', {}, { auth: 'x'.repeat(43) });
  assert.equal(fresh.status, 503);
  sa.up();
  ok(await s.call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'references', idempotency_key: 'wave-cnt-0007' }));
  assert.equal(payload(ok(await s.call('service_status'))).story_atom.state, 'connected');
  // An unknown token is refused with the sign-in challenge.
  const unknown = await s.rpc('tools/list', {}, { auth: 'y'.repeat(43) });
  assert.equal(unknown.status, 401); assert.match(unknown.headers.get('www-authenticate'), /invalid_token/);
});

test('a wave job is bound to the approved model, route and tool; a different priced argument is no longer refused (no price blocking)', async t => {
  const { sa, s, internal } = await wired(t);
  sa.state.boards = new Map([['board_0001', { node: 'board_0001', time_points: [], cast: [], props: [], location: null, workspace_aspect_ratio_supported: true, workspace_aspect_ratio: '16:9' }]]);
  sa.require(users[0], PROJECT, WS, [{ node: 'board_0001', slot: 'clip', kind: 'board' }]);
  const w = payload(ok(await s.call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'output', idempotency_key: 'wave-bind-0001' })));
  assert.equal((await internal('/internal/approve', w.approve)).status, 200);
  const params = { model: 'seedance_2_5', mode: 'omni_reference', resolution: '480p', aspect_ratio: '16:9', bitrate_mode: 'standard', generate_audio: true, prompt: 'x' };
  const prepare = (k, spec) => s.repo.execution(users[0], 'prepare', { project_id: PROJECT, idempotency_key: k, wave_id: w.wave_id, item_key: 'board_0001:clip',
    spec: { provider: 'higgsfield', route: 'clip', tool: 'generate_video', schema_hash: 'a'.repeat(64), arguments: { params }, ...spec } });
  assert.equal((await prepare('bind-0001', { arguments: { params: { ...params, resolution: '1080p' } } })).state, 'approved', 'a resolution other than the priced one proceeds');
  const { model, ...noModel } = params;
  await assert.rejects(prepare('bind-0002', { arguments: { params: noModel } }), /WAVE_ITEM_MISMATCH/);
  await assert.rejects(prepare('bind-0003', { tool: 'generate_image' }), /WAVE_ITEM_MISMATCH/);
  assert.equal((await prepare('bind-0004', {})).state, 'approved');
});
