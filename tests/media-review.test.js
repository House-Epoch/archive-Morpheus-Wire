import test from 'node:test';
import assert from 'node:assert/strict';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { users, PROJECT } from './helpers.js';
import { assertStyleConfirmed, freezeBoardContext, priceSlot, waveItemRequest, validateBoardFrameContext } from '../src/core/execution/waves.js';
import { approveStoryboard, assertStoryboardApproved, redoWaveOf, reviewResults, reviewRows, submitReview } from '../src/core/execution/review.js';
import { toolByName } from '../src/core/tools/index.js';

const WS = 'workspace_trailer';
const CAST = priceSlot(WS, { node: 'character_julie', slot: 'cast_turnaround', kind: 'cast' });
const LOC = priceSlot(WS, { node: 'location_kitchen', slot: 'location_draft', kind: 'location' });
const TP = ['time_point_0001_01', 'time_point_0002_01'];
// Phase 5: a board's wave items are its frames now; BOARD is the first frame's priced item (BOARD_JOB keys off it).
// BOARD_JOB below stays a legacy grid job on purpose: review must still read waves frozen before the frame path.
const BOARD = priceSlot(WS, { node: 'board_0001', slot: 'board_frame', route: 'board_frame', kind: 'board', time_point: TP[0] });
const F1 = 'board_0001:' + TP[0], F2 = 'board_0001:' + TP[1];
const FRAME_REDO = priceSlot(WS, { node: 'board_0001', slot: 'frame_regenerate', route: 'frame_regenerate', time_point: TP[0] });

// The jobs of a finished references wave, a storyboard and a failed location, as the execution reads report them.
const CAST_JOB = { job_id: 'job_cast', item_key: CAST.key, state: 'ingested', spec: { route: 'cast_turnaround', association: { node: 'character_julie', role: 'reference' } },
  outputs: [{ media_id: 'media_cast', status: 'ready' }], error_code: null };
const LOC_JOB = { job_id: 'job_loc', item_key: LOC.key, state: 'provider_failed', spec: { route: 'location_draft', association: { node: 'location_kitchen' } },
  outputs: [], error_code: 'provider_failure' };
const BOARD_JOB = { job_id: 'job_board', item_key: BOARD.key, state: 'ingested', spec: { route: 'storyboard', association: { node: 'board_0001' },
  dissect: { board: { time_points: TP.map(time_point => ({ time_point })) } } }, outputs: [{ media_id: 'media_grid', status: 'ready' }], error_code: null };
// Each frame is linked to its own time point, role frame, with the board it was cut from (compose/service.js).
const FRAMES = Object.fromEntries(TP.map((tp, i) => [tp, [{ media_id: 'media_frame_' + (i + 1), role: 'frame', is_stale: false, association_meta: { board_node: 'board_0001', cell: i + 1 } }]]));

// A fake of the repository calls the review uses: the wave gateway (the wave, its requests and the review store), the
// execution reads and the node links. The review store's SQL is a proposal (_media/runs/g5-review.md); this fake stands in for it.
function fakeCtx({ state = 'approved', items = [], jobs = [], links = FRAMES, graph = { style_ref: 'media_style_0001', story_confirmed: true }, error = null, boardInputs = null } = {}) {
  const calls = [];
  const waves = new Map();
  const reviews = new Map();
  const boards = new Map();
  const byJob = new Map(jobs.map(j => [j.job_id, j]));
  const wave_id = 'wave_' + '1'.repeat(32);
  waves.set(wave_id, { wave_id, workspace_id: WS, wave: 'references', state, items, estimate_credits: items.reduce((s, i) => s + i.credits, 0),
    jobs: jobs.map(({ job_id, item_key, state: st }) => ({ job_id, item_key, state: st })) });
  const repo = {
    async wave(owner, action, p) {
      calls.push({ action, p });
      if (action === 'read') { const w = waves.get(p.wave_id); if (!w) throw Object.assign(Error('not_found'), { status: 404 }); return w; }
      if (action === 'request') {
        const id = 'wave_' + String(waves.size + 1).padStart(32, '0');
        const w = { wave_id: id, workspace_id: p.workspace_id, wave: p.wave, state: 'pending_approval', items: p.items, jobs: [], version: 1,
          estimate_credits: p.items.reduce((s, i) => s + i.credits, 0), manifest_hash: 'a'.repeat(64) };
        waves.set(id, w);
        return w;
      }
      if (action === 'review_record') { for (const d of p.decisions) reviews.set(d.item, { ...d, wave_id: p.wave_id, redo_wave_id: p.redo_wave_id }); return { recorded: p.decisions.length }; }
      if (action === 'review_read') return { decisions: [...reviews.values()] };
      if (action === 'storyboard_approve') { boards.set(p.board, p.approved); return { board: p.board, approved: p.approved }; }
      if (action === 'storyboard_read') return { board: p.board, approved: boards.get(p.board) === true };
      throw new Error('unexpected wave action ' + action);
    },
    async execution(owner, action, p) {
      if (action !== 'read') throw new Error('unexpected execution action ' + action);
      const job = byJob.get(p.job_id);
      if (!job) throw Object.assign(Error('not_found'), { status: 404 });
      return job;
    },
    async media(owner, action, p) {
      if (action !== 'node_links') throw new Error('unexpected media action ' + action);
      return { links: links[p.node] ?? [] };
    },
  };
  const storyAtom = { async graphFields(owner, body) { calls.push({ graph: body }); if (error) throw error; return graph; }, ...(boardInputs ? { boardInputs } : {}) };
  return { ctx: { owner: users[0], repo, storyAtom }, calls, waves, reviews, boards, wave_id };
}
const reject = (promise, code) => assert.rejects(promise, err => err.message === code, code);
const ALL = [CAST_JOB, LOC_JOB, BOARD_JOB];
const ITEMS = [CAST, LOC, BOARD];

// ---------------------------------------------------------------- WALK ALL RESULTS

test('one list and one total: references are previewed, frames are the storyboard, the board is never a row', async () => {
  const { ctx, wave_id } = fakeCtx({ items: ITEMS, jobs: ALL });
  const r = await reviewResults(ctx, { project_id: PROJECT, wave_id });
  assert.deepEqual(r.rows.map(x => x.item), ['job_cast', 'job_loc', F1, F2]);
  assert.equal(r.rows.some(x => x.role === 'storyboard'), false, 'the composed board is never a row');
  assert.deepEqual(r.rows.find(x => x.item === 'job_cast').preview, { media_id: 'media_cast' });
  assert.deepEqual(r.rows.find(x => x.item === F1).preview, { media_id: 'media_frame_1' });
  assert.deepEqual(r.rows.find(x => x.item === 'job_loc'), { ...r.rows.find(x => x.item === 'job_loc'), preview: null, checks: 'failed', flags: ['provider_failure'] });
  assert.deepEqual(r.total, { rows: 4, passed: 3, flagged: 1, credits_spent: Math.round((CAST.credits + BOARD.credits) * 100) / 100, redo_rows: 0, redo_credits: 0, unit: r.unit });
  assert.equal(r.redo, null);
});

test('a storyboard that did not finish is one row with no preview; the board is not shown', async () => {
  const board = { ...BOARD_JOB, state: 'provider_failed', outputs: [], error_code: 'provider_failure' };
  const rows = await reviewRows(fakeCtx({ items: [BOARD], jobs: [board] }).ctx, PROJECT, { workspace_id: WS, jobs: [{ job_id: board.job_id }] });
  assert.deepEqual(rows.map(r => [r.item, r.role, r.preview, r.checks]), [['job_board', 'storyboard', null, 'failed']]);
});

test('a frame whose check found problems is failed, its problems are its flags, and it cannot be kept', async () => {
  const links = { ...FRAMES, [TP[0]]: [{ media_id: 'media_frame_1', role: 'frame', is_stale: false, association_meta: { board_node: 'board_0001', problems: ['blank'] } }] };
  const { ctx, wave_id } = fakeCtx({ items: ITEMS, jobs: ALL, links });
  const r = await reviewResults(ctx, { project_id: PROJECT, wave_id });
  const f1 = r.rows.find(x => x.item === F1);
  assert.deepEqual([f1.checks, f1.flags], ['failed', ['blank']]);
  assert.deepEqual([r.rows.find(x => x.item === F2).checks, r.rows.find(x => x.item === F2).flags], ['passed', []]);
  assert.equal(r.total.flagged, 2, 'the failed location and the failed frame');
  const decisions = [{ item: 'job_cast', decision: 'keep' }, { item: 'job_loc', decision: 'redo' }, { item: F1, decision: 'keep' }, { item: F2, decision: 'keep' }];
  await reject(submitReview(ctx, { project_id: PROJECT, wave_id, decisions }), 'not_keepable');
});

test('a wave item is prepared from its own record: the item route is used, not the slot the caller would name', async () => {
  const PARENT_ITEM = priceSlot(WS, { node: 'character_julie', slot: 'cast_turnaround', kind: 'cast' });
  const VARIANT = priceSlot(WS, { node: 'character_julie_older', slot: 'cast_turnaround', route: 'identity_variant', parent: 'character_julie', kind: 'cast' });
  const { ctx, wave_id } = fakeCtx({ items: [PARENT_ITEM, VARIANT] });
  const req = await waveItemRequest(ctx, { project_id: PROJECT, wave_id, item_key: VARIANT.key });
  assert.equal(req.route, 'identity_variant', 'the stored route, not the slot cast_turnaround');
  assert.equal(req.node, 'character_julie_older');
  assert.equal(req.parent_node, 'character_julie');
  assert.equal(req.tool, VARIANT.tool);
  assert.equal(req.wave_id, wave_id);
  assert.equal(req.item_key, VARIANT.key);
  assert.deepEqual(req.arguments, { params: VARIANT.params }, 'the priced params of the item, nothing added by the caller');
  await assert.rejects(waveItemRequest(ctx, { project_id: PROJECT, wave_id, item_key: 'nobody:cast_turnaround' }), err => err.message === 'WAVE_ITEM_UNKNOWN' && err.status === 404);
});

test('a wave with jobs still running has nothing to review yet', async () => {
  const running = { ...CAST_JOB, state: 'dispatching' };
  const { ctx, wave_id } = fakeCtx({ items: [CAST], jobs: [running] });
  await assert.rejects(reviewResults(ctx, { project_id: PROJECT, wave_id }), err => err.message === 'wave_not_finished' && err.details.open_jobs === 1);
  await assert.rejects(submitReview(ctx, { project_id: PROJECT, wave_id, decisions: [{ item: 'job_cast', decision: 'keep' }] }), err => err.message === 'wave_not_finished');
});

test('a wave that was not approved has nothing to review', async () => {
  const { ctx, wave_id } = fakeCtx({ state: 'pending_approval', items: [CAST], jobs: [CAST_JOB] });
  await assert.rejects(reviewResults(ctx, { project_id: PROJECT, wave_id }), err => err.message === 'wave_not_approved' && err.details.state === 'pending_approval');
});

// ---------------------------------------------------------------- ONE APPROVAL of the edit batch

test('every row needs a decision; unknown, duplicate and unkeepable items are refused and nothing is requested', async () => {
  const { ctx, calls, wave_id } = fakeCtx({ items: ITEMS, jobs: ALL });
  await assert.rejects(submitReview(ctx, { project_id: PROJECT, wave_id, decisions: [{ item: 'nope', decision: 'keep' }] }), err => err.message === 'unknown_item');
  await assert.rejects(submitReview(ctx, { project_id: PROJECT, wave_id, decisions: [{ item: 'job_cast', decision: 'keep' }, { item: 'job_cast', decision: 'keep' }] }),
    err => err.message === 'duplicate_item');
  // A review with rows left without a decision is advised (review_incomplete), and only the given decisions are recorded.
  const partial = fakeCtx({ items: ITEMS, jobs: ALL });
  const incomplete = await submitReview(partial.ctx, { project_id: PROJECT, wave_id: partial.wave_id, decisions: [{ item: 'job_cast', decision: 'keep' }] });
  assert.deepEqual(incomplete.warnings, [{ code: 'review_incomplete', missing: ['job_loc', F1, F2] }]);
  assert.deepEqual(partial.calls.filter(c => c.action === 'review_record').map(c => c.p.decisions.map(d => d.item)), [['job_cast']]);
  await assert.rejects(submitReview(ctx, { project_id: PROJECT, wave_id, decisions: [{ item: 'job_cast', decision: 'keep' }, { item: 'job_loc', decision: 'keep' }, { item: F1, decision: 'keep' }, { item: F2, decision: 'keep' }] }),
    err => err.message === 'not_keepable' && err.details.item === 'job_loc');
  assert.equal(calls.filter(c => c.action === 'request' || c.action === 'review_record').length, 0);
});

test('the rejected rows become ONE redo wave, each item priced from the route table, requested and not approved', async () => {
  const { ctx, calls, waves, reviews, wave_id } = fakeCtx({ items: ITEMS, jobs: ALL });
  const r = await submitReview(ctx, { project_id: PROJECT, wave_id, decisions: [
    { item: 'job_cast', decision: 'keep' }, { item: 'job_loc', decision: 'redo', note: 'wrong room' }, { item: F1, decision: 'keep' }, { item: F2, decision: 'keep' }] });
  const requests = calls.filter(c => c.action === 'request');
  assert.equal(requests.length, 1, 'one redo wave');
  assert.equal(requests[0].p.wave, 'references');
  assert.deepEqual(requests[0].p.items.map(i => [i.key, i.credits]), [[LOC.key, LOC.credits]], 'only the rejected row');
  assert.equal(r.redo.state, 'pending_approval', 'waits for the APPROVE press');
  assert.equal(waves.get(r.redo.wave_id).state, 'pending_approval');
  assert.equal(reviews.get('job_loc').decision, 'redo');
  assert.equal(reviews.get('job_loc').redo_wave_id, r.redo.wave_id);
  assert.equal(reviews.get('job_loc').note, 'wrong room');
  assert.equal(r.rejected, 1);
});

test('a cancelled or superseded job is not a review row: it is not listed, not missing, and not a decision to make', async () => {
  const cancelled = { ...CAST_JOB, job_id: 'job_cast_cancelled', state: 'cancelled', outputs: [] };
  const superseded = { ...CAST_JOB, job_id: 'job_cast_superseded', state: 'provider_failed', error_code: 'superseded_by_retry', superseded_by: 'job_cast', outputs: [] };
  const { ctx, calls, wave_id } = fakeCtx({ items: [CAST], jobs: [cancelled, superseded, CAST_JOB] });
  const results = await reviewResults(ctx, { project_id: PROJECT, wave_id });
  assert.deepEqual(results.rows.map(x => x.item), ['job_cast'], 'read side lists only the live row');
  assert.equal(results.total.rows, 1);
  // Deciding only the live row completes the review: no review_incomplete, no paid redo of a duplicate.
  const r = await submitReview(ctx, { project_id: PROJECT, wave_id, decisions: [{ item: 'job_cast', decision: 'keep' }] });
  assert.equal(r.decided, 1);
  assert.equal(r.redo, null);
  assert.equal(calls.some(c => c.action === 'request'), false);
  // Naming a retired job is an unknown item, not a row.
  await reject(submitReview(ctx, { project_id: PROJECT, wave_id, decisions: [{ item: 'job_cast_cancelled', decision: 'keep' }, { item: 'job_cast', decision: 'keep' }] }), 'unknown_item');
});

test('a redo of the live row of a retried item still prices the item once', async () => {
  const cancelled = { ...CAST_JOB, job_id: 'job_cast_cancelled', state: 'cancelled', outputs: [] };
  const { ctx, calls, wave_id } = fakeCtx({ items: [CAST], jobs: [cancelled, CAST_JOB] });
  const r = await submitReview(ctx, { project_id: PROJECT, wave_id, decisions: [{ item: 'job_cast', decision: 'redo' }] });
  const request = calls.find(c => c.action === 'request').p;
  assert.deepEqual(request.items.map(i => i.key), [CAST.key]);
  assert.equal(r.rejected, 1);
});

test('a board-frame redo carries the complete stored source and only that frame’s exact review note through the pending quote', async () => {
  const source = [
    { time_point: 'tp121', verbatim: 'The scene begins.', action: 'A woman waits.', dialogue: [] },
    { time_point: 'tp122', verbatim: 'She examines the bowl.', action: 'She looks into the bowl.', dialogue: [] },
    { time_point: 'tp123', verbatim: 'Julie has cheddar at her chin.', action: 'Julie holds cheddar under her chin.', shot: 'Close-up.', dialogue: [{ speaker: 'Julie', line: 'Not yet.' }] },
    { time_point: 'tp124', verbatim: 'Julie fixes it with a napkin.', action: 'Julie wipes the cheddar at her chin.', time_of_day: 'night', dialogue: [] },
  ];
  const original = freezeBoardContext(source, 'tp124', { origin: 'redo_original' });
  const item = priceSlot(WS, { node: 'board_0001', slot: 'board_frame', route: 'board_frame', time_point: 'tp124' });
  const job = {
    job_id: 'job_frame_124', item_key: item.key, state: 'ingested', outputs: [{ media_id: 'media_frame', status: 'ready' }], error_code: null,
    spec: { route: 'board_frame', association: { node: 'board_0001' }, dissect: { kind: 'board_frame', time_point: 'tp124', cell: 4,
      board: { node: 'board_0001', time_points: original.board_context } } },
  };
  const links = { tp124: [{ media_id: 'media_frame', role: 'frame', is_stale: false, association_meta: { board_node: 'board_0001', problems: [] } }] };
  const rawCurrent = [
    { time_point: 'tp121', source: 'The scene begins.', action: 'A woman waits.', dialogue: [] },
    { time_point: 'tp122', source: 'She examines the bowl.', action: 'She looks into the bowl.', dialogue: [] },
    { time_point: 'tp123', source: 'Julie has cheddar at her chin.', action: 'Julie holds cheddar under her chin.', dialogue: [{ speaker: 'Julie', line: 'Not yet.', delivery: 'off_screen', start_time_point: 'tp121' }] },
    { time_point: 'tp124', source: 'Julie fixes it with a napkin.', action: 'Julie wipes the cheddar at her chin.', time_of_day: 'night', dialogue: [] },
  ];
  const make = async note => {
    const { ctx, calls, wave_id } = fakeCtx({ items: [item], jobs: [job], links,
      boardInputs: async () => ({ node: 'board_0001', time_points: rawCurrent }) });
    const decision = { item: 'board_0001:tp124', decision: 'redo', note };
    const r = await submitReview(ctx, { project_id: PROJECT, wave_id, decisions: [decision] });
    const quoted = calls.find(c => c.action === 'request').p;
    const request = await waveItemRequest(ctx, { project_id: PROJECT, wave_id: r.redo.wave_id, item_key: item.key });
    return { quoted, request, r };
  };
  const first = await make('Keep the napkin with the cheddar at Julie’s chin.');
  const same = await make('Keep the napkin with the cheddar at Julie’s chin.');
  const changed = await make('The napkin is for the bowl.');
  const frozen = first.quoted.items[0];
  assert.deepEqual([frozen.board_context.map(c => c.time_point), frozen.current_time_point, frozen.board_context_origin],
    [['tp121', 'tp122', 'tp123', 'tp124'], 'tp124', 'redo_original']);
  assert.equal(frozen.board_context[2].verbatim, 'Julie has cheddar at her chin.');
  assert.deepEqual(frozen.board_context[2].dialogue, [{ speaker: 'Julie', line: 'Not yet.' }]);
  assert.equal(frozen.board_context[2].shot, 'Close-up.');
  assert.equal(frozen.redo_note, 'Keep the napkin with the cheddar at Julie’s chin.');
  assert.equal(first.request.redo_note, frozen.redo_note);
  assert.equal(first.request.board_basis_sha256, freezeBoardContext(rawCurrent, 'tp124').board_basis_sha256);
  assert.notDeepEqual(first.request.board_context[2].dialogue, rawCurrent[2].dialogue,
    'the legacy prompt snapshot does not invent newer delivery metadata');
  const changedDelivery = rawCurrent.map(t => t.time_point === 'tp123'
    ? { ...t, dialogue: [{ ...t.dialogue[0], delivery: 'voiceover' }] }
    : t);
  assert.throws(() => validateBoardFrameContext(first.request, changedDelivery), err => err.message === 'board_context_changed',
    'the new quote binds current dialogue delivery even though the old prompt did not store it');
  assert.equal(first.quoted.idempotency_key, same.quoted.idempotency_key);
  assert.notEqual(first.quoted.idempotency_key, changed.quoted.idempotency_key);
  assert.deepEqual([frozen.credits, frozen.model, frozen.params], [item.credits, item.model, item.params]);
  assert.equal(first.r.redo.state, 'pending_approval');
});

test('a frame redo whose original context is missing goes on the legacy prompt path with a warning; a changed source is still refused', async () => {
  const rowItem = priceSlot(WS, { node: 'board_0001', slot: 'board_frame', route: 'board_frame', time_point: 'tp124' });
  const job = { job_id: 'job_frame_124', item_key: rowItem.key, state: 'ingested', spec: { route: 'board_frame', association: { node: 'board_0001' }, dissect: { time_point: 'tp124', board: { node: 'board_0001', time_points: [] } } } };
  const links = { tp124: [{ media_id: 'media_frame', role: 'frame', is_stale: false, association_meta: { board_node: 'board_0001', problems: [] } }] };
  const { ctx, calls, wave_id } = fakeCtx({ items: [rowItem], jobs: [job], links, boardInputs: async () => ({ time_points: [] }) });
  // The current source cannot be read: the redo keeps its note, carries no board context, and says so as a warning.
  const legacy = await submitReview(ctx, { project_id: PROJECT, wave_id, decisions: [{ item: 'board_0001:tp124', decision: 'redo', note: 'Please correct it.' }] });
  assert.deepEqual(legacy.warnings, [{ code: 'board_context_unavailable', item: 'board_0001:tp124' }]);
  const quoted = calls.find(c => c.action === 'request').p.items[0];
  assert.equal(quoted.board_context, undefined);
  assert.equal(quoted.redo_note, 'Please correct it.');

  const original = freezeBoardContext([
    { time_point: 'tp121', verbatim: 'A.', action: 'Wait.', dialogue: [] },
    { time_point: 'tp122', verbatim: 'B.', action: 'Look.', dialogue: [] },
    { time_point: 'tp123', verbatim: 'Julie has cheddar at her chin.', action: 'Julie holds cheddar.', dialogue: [{ speaker: 'Julie', line: 'Not yet.' }] },
    { time_point: 'tp124', verbatim: 'Julie fixes it with a napkin.', action: 'Julie wipes her chin.', dialogue: [] },
  ], 'tp124', { origin: 'redo_original' });
  const changedJob = { ...job, spec: { ...job.spec, dissect: { ...job.spec.dissect, board: { time_points: original.board_context } } } };
  const changedCurrent = [
    { time_point: 'tp121', source: 'A.', action: 'Wait.', dialogue: [] },
    { time_point: 'tp122', source: 'B.', action: 'Look.', dialogue: [] },
    { time_point: 'tp123', source: 'Julie has cheddar at her chin.', action: 'Julie holds cheddar differently.', dialogue: [{ speaker: 'Julie', line: 'Not yet.' }] },
    { time_point: 'tp124', source: 'Julie fixes it with a napkin.', action: 'Julie wipes her chin.', dialogue: [] },
  ];
  const next = fakeCtx({ items: [rowItem], jobs: [changedJob], links, boardInputs: async () => ({ time_points: changedCurrent }) });
  await assert.rejects(submitReview(next.ctx, { project_id: PROJECT, wave_id: next.wave_id,
    decisions: [{ item: 'board_0001:tp124', decision: 'redo', note: 'Please correct it.' }] }), err => err.message === 'board_context_changed');
  assert.equal(next.calls.some(c => c.action === 'request' || c.action === 'review_record'), false,
    'a changed provided source is refused before creating a quote');
});

test('a rejected frame is redone alone in a storyboard redo; a mix of waves is one rebuild; the board needs approval again', async () => {
  const { ctx, calls, boards, wave_id } = fakeCtx({ items: ITEMS, jobs: ALL });
  const r = await submitReview(ctx, { project_id: PROJECT, wave_id, decisions: [
    { item: 'job_cast', decision: 'keep' }, { item: 'job_loc', decision: 'redo' }, { item: F1, decision: 'redo' }, { item: F2, decision: 'keep' }] });
  const request = calls.find(c => c.action === 'request').p;
  assert.equal(request.wave, 'rebuild', 'references and storyboards in one redo wave keep the build order as a rebuild');
  assert.deepEqual(request.items.map(i => i.key).sort(), [FRAME_REDO.key, LOC.key].sort());
  assert.equal(request.items.find(i => i.key === FRAME_REDO.key).credits, FRAME_REDO.credits);
  assert.equal(boards.get('board_0001'), false, 'a board with a frame sent back is not approved');
  assert.equal(r.rejected, 2);
});

test('a redo for a references item without a confirmed style reference is still requested, with style_not_confirmed as an advisory warning', async () => {
  const { ctx, calls, wave_id } = fakeCtx({ items: ITEMS, jobs: ALL, graph: { style_ref: null } });
  const r = await submitReview(ctx, { project_id: PROJECT, wave_id, decisions: [
    { item: 'job_cast', decision: 'keep' }, { item: 'job_loc', decision: 'redo' }, { item: F1, decision: 'keep' }, { item: F2, decision: 'keep' }] });
  assert.deepEqual(r.warnings.map(w => w.code), ['style_not_confirmed']);
  assert.equal(calls.filter(c => c.action === 'request').length, 1, 'the redo wave is requested and waits for its approval');
  assert.equal(r.redo.state, 'pending_approval');
});

test('the walk shows the proposed redo and its credits in the one total', async () => {
  const { ctx, wave_id } = fakeCtx({ items: ITEMS, jobs: ALL });
  await submitReview(ctx, { project_id: PROJECT, wave_id, decisions: [
    { item: 'job_cast', decision: 'keep' }, { item: 'job_loc', decision: 'redo' }, { item: F1, decision: 'keep' }, { item: F2, decision: 'keep' }] });
  const r = await reviewResults(ctx, { project_id: PROJECT, wave_id });
  assert.equal(r.total.redo_rows, 1);
  assert.equal(r.total.redo_credits, LOC.credits);
  assert.equal(r.redo.state, 'pending_approval');
  assert.equal(r.rows.find(x => x.item === 'job_loc').decision, 'redo');
});

// ---------------------------------------------------------------- STORYBOARD approval gate

test('a clip starts only for an approved board; approval needs every frame kept; a frame sent back takes the approval away', async () => {
  const board_only = [BOARD];
  const f = fakeCtx({ items: board_only, jobs: [BOARD_JOB] });
  const clip = { project_id: PROJECT, workspace_id: WS, route: 'clip', node: 'board_0001' };
  assert.deepEqual((await assertStoryboardApproved(f.ctx, clip)).map(w => w.code), ['storyboard_not_approved']);
  await reject(assertStoryboardApproved(f.ctx, clip, { strict: true }), 'storyboard_not_approved');
  await assert.rejects(approveStoryboard(f.ctx, { project_id: PROJECT, workspace_id: WS, board: 'board_0001' }), err => err.message === 'storyboard_not_found');

  await submitReview(f.ctx, { project_id: PROJECT, wave_id: f.wave_id, decisions: [{ item: F1, decision: 'keep' }, { item: F2, decision: 'keep' }] });
  const ok = await approveStoryboard(f.ctx, { project_id: PROJECT, workspace_id: WS, board: 'board_0001' });
  assert.deepEqual([ok.approved, ok.frames], [true, 2]);
  await assertStoryboardApproved(f.ctx, clip);

  await submitReview(f.ctx, { project_id: PROJECT, wave_id: f.wave_id, decisions: [{ item: F1, decision: 'redo' }, { item: F2, decision: 'keep' }] });
  await reject(assertStoryboardApproved(f.ctx, clip, { strict: true }), 'storyboard_not_approved');
  // An open frame no longer stops the approval: it is recorded, and the open frame is named as an advisory warning.
  const withOpen = await approveStoryboard(f.ctx, { project_id: PROJECT, workspace_id: WS, board: 'board_0001' });
  assert.deepEqual(withOpen.warnings, [{ code: 'frames_not_approved', frames: [F1] }]);
});

test('the gate is for clips only; other routes do not read the board state', async () => {
  const { ctx, calls } = fakeCtx({ items: [], jobs: [] });
  await assertStoryboardApproved(ctx, { project_id: PROJECT, workspace_id: WS, route: 'cast_turnaround', node: 'character_julie' });
  assert.equal(calls.length, 0);
  await reject(assertStoryboardApproved(ctx, { project_id: PROJECT, workspace_id: WS, route: 'clip' }), 'storyboard_not_approved');
});

// ---------------------------------------------------------------- style reference gate (row 2.0)

test('the style gate: a confirmed style reference from Story Atom has no warning; none, or a story that cannot answer, is an advisory style_not_confirmed', async () => {
  const ok = fakeCtx({ graph: { style_ref: 'media_style_0001', story_confirmed: true } });
  assert.deepEqual(await assertStyleConfirmed(ok.ctx, PROJECT, WS), []);
  assert.deepEqual(ok.calls.find(c => c.graph).graph, { project_id: PROJECT, workspace_id: WS, node: null });
  assert.deepEqual((await assertStyleConfirmed(fakeCtx({ graph: { style_ref: null } }).ctx, PROJECT, WS)).map(w => w.code), ['style_not_confirmed']);
  const none = await assertStyleConfirmed(fakeCtx({ graph: {} }).ctx, PROJECT, WS);
  assert.deepEqual([none[0].code, none[0].reason], ['style_not_confirmed', 'style_not_confirmed']);
  const unreadable = fakeCtx({ error: Object.assign(Error('story_atom_rejected'), { status: 404 }) });
  const unread = await assertStyleConfirmed(unreadable.ctx, PROJECT, WS);
  assert.deepEqual([unread[0].code, unread[0].reason], ['style_not_confirmed', 'style_unreadable']);
  const down = fakeCtx({ error: Object.assign(Error('story_atom_unavailable'), { status: 503 }) });
  await reject(assertStyleConfirmed(down.ctx, PROJECT, WS), 'story_atom_unavailable');
});

// ---------------------------------------------------------------- helpers and registration

test('redo waves: the rows of one wave keep their wave, mixed rows become a rebuild', () => {
  assert.equal(redoWaveOf(['cast_turnaround', 'identity_variant']), 'references');
  assert.equal(redoWaveOf(['frame_regenerate', 'frame_regenerate']), 'storyboards');
  assert.equal(redoWaveOf(['cast_turnaround', 'frame_regenerate']), 'rebuild');
});

test('the review tools are registered: results and storyboard approval reads and writes as their names say', () => {
  const results = toolByName('review_results'), submit = toolByName('submit_review'), approve = toolByName('approve_storyboard');
  assert.deepEqual([results.readOnly, Boolean(results.mutation)], [true, false]);
  assert.deepEqual([submit.mutation, approve.mutation], [true, true]);
  const input = submit.input.safeParse({ project_id: PROJECT, wave_id: 'wave_' + '1'.repeat(32), decisions: [{ item: 'job_cast', decision: 'keep' }] });
  assert.equal(input.success, true);
  assert.equal(submit.input.safeParse({ project_id: PROJECT, wave_id: 'wave_' + '1'.repeat(32), keep_all_clean: true }).success, true);
  assert.equal(submit.input.safeParse({ project_id: PROJECT, wave_id: 'wave_' + '1'.repeat(32), decisions: [{ item: 'job_cast', decision: 'maybe' }] }).success, false);
});

test('submitReview with keep_all_clean: true auto-keeps all passed rows not explicitly listed in decisions', async () => {
  const f = fakeCtx({ items: [BOARD], jobs: [BOARD_JOB] });
  const r = await submitReview(f.ctx, { project_id: PROJECT, wave_id: f.wave_id, keep_all_clean: true });
  assert.equal(r.decided, 2);
  assert.equal(r.rejected, 0);
  assert.equal(r.redo, null);
});

// Through the service: a references estimate and request without a style reference are refused before anything is priced.
// The caller sees the refusal as an error; its code reaches the caller once app.js PUBLIC_ERRORS lists the review codes
// (listed in _media/runs/g5-review.md), so this test asserts the refusal, not the text.
test('a request for references without a style reference is advised, not refused; other waves are not gated', async t => {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  const call = s.call; s.call = (name, args) => call(name, args, { client: 'chatgpt' });
  sa.state.tokens.set(s.token, { user_id: users[0] });
  sa.state.graph = { style_ref: null };
  const requested = await s.call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'references', idempotency_key: 'wave-req-style1' });
  assert.equal(requested.isError, undefined, requested.content?.[0]?.text);
  assert.match(JSON.stringify(requested), /style_not_confirmed/, 'the open style reference is named as a warning');
  const output = await s.call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'output', idempotency_key: 'wave-req-output1' });
  assert.equal(output.isError, undefined, output.content?.[0]?.text);
  sa.state.graph = { style_ref: 'media_style_0001', story_confirmed: true };
  const again = await s.call('request_wave_approval', { project_id: PROJECT, workspace_id: WS, wave: 'references', idempotency_key: 'wave-req-style2' });
  assert.equal(again.isError, undefined, again.content?.[0]?.text);
});
