import test from 'node:test';
import assert from 'node:assert/strict';
import { assertCastSheets, assertStyleConfirmed, inspectBoardManifest, priceSlot, waveItemRequest } from '../src/core/execution/waves.js';
import { approveStoryboard, assertStoryboardApproved, submitReview } from '../src/core/execution/review.js';

// Workflow-order refusals are advisories: the function returns a warning, the wave or approval still goes on, and only the
// hard stops (strict callers, ids, decisions, Story Atom down) throw. Each test drives the real function with a small fake.

const OWNER = 'user_nik';
const PROJECT = 'project_' + 'p'.repeat(24), WS = 'workspace_' + 'w'.repeat(24), BOARD = 'board_0001';
const TP = ['time_point_0001_01', 'time_point_0002_01'];
const frameItem = tp => BOARD + ':' + tp;

// A fake of the calls these functions make: the wave gateway (waves, requests, review store, storyboard approvals), the
// execution reads of finished jobs, and the node links of frames. calls records every wave action.
function fakeCtx({ waves = [], jobs = [], decisions = [], graph = { style_ref: 'media_style_0001', story_confirmed: true }, boardInputs, links = {} } = {}) {
  const calls = [];
  const store = new Map(waves.map(w => [w.wave_id, w]));
  const boards = new Map();
  const repo = {
    async wave(owner, action, p) {
      calls.push({ owner, action, p });
      if (action === 'read') {
        const w = store.get(p.wave_id);
        if (!w) throw Object.assign(new Error('not_found'), { status: 404 });
        return w;
      }
      if (action === 'request') {
        const wave_id = 'wave_' + String(store.size + 1).padStart(32, '0');
        const w = { wave_id, workspace_id: p.workspace_id, wave: p.wave, state: 'pending_approval', items: p.items, jobs: [],
          estimate_credits: p.items.reduce((sum, i) => sum + i.credits, 0) };
        store.set(wave_id, w);
        return w;
      }
      if (action === 'review_read') return { decisions };
      if (action === 'review_record') return { recorded: p.decisions.length };
      if (action === 'storyboard_approve') { boards.set(p.board, p.approved); return { board: p.board, approved: p.approved }; }
      if (action === 'storyboard_read') return { board: p.board, approved: boards.get(p.board) === true };
      throw new Error('unexpected wave action ' + action);
    },
    async execution(owner, action, p) {
      if (action !== 'read') throw new Error('unexpected execution action ' + action);
      const job = jobs.find(j => j.job_id === p.job_id);
      if (!job) throw Object.assign(new Error('not_found'), { status: 404 });
      return job;
    },
    async media(owner, action, p) {
      if (action !== 'node_links') throw new Error('unexpected media action ' + action);
      return { links: links[p.node] ?? [] };
    },
  };
  const storyAtom = { async graphFields() { return graph; }, ...(boardInputs ? { boardInputs } : {}) };
  return { ctx: { owner: OWNER, repo, storyAtom }, calls, store, boards };
}

const frameLink = (tp, extra = {}) => ({ media_id: 'media_' + tp, role: 'frame', is_stale: false, association_meta: { board_node: BOARD, ...extra } });

// Two finished cast references: Julie (its redo will carry a note) and Evan.
const JULIE = priceSlot(WS, { node: 'character_julie', slot: 'cast_turnaround', kind: 'cast' });
const EVAN = priceSlot(WS, { node: 'character_evan', slot: 'cast_turnaround', kind: 'cast' });
const JOB_JULIE = { job_id: 'job_julie', item_key: JULIE.key, state: 'ingested', spec: { route: 'cast_turnaround', association: { node: 'character_julie', role: 'reference' } },
  outputs: [{ media_id: 'media_julie', status: 'ready' }], error_code: null };
const JOB_EVAN = { job_id: 'job_evan', item_key: EVAN.key, state: 'ingested', spec: { route: 'cast_turnaround', association: { node: 'character_evan', role: 'reference' } },
  outputs: [{ media_id: 'media_evan', status: 'ready' }], error_code: null };
const REFERENCES = { wave_id: 'wave_' + '1'.repeat(32), workspace_id: WS, wave: 'references', state: 'approved', items: [JULIE, EVAN],
  jobs: [{ job_id: 'job_julie', item_key: JULIE.key, state: 'ingested' }, { job_id: 'job_evan', item_key: EVAN.key, state: 'ingested' }] };

test('an unapproved board is an advisory storyboard_not_approved; strict throws it; a non-gated route has nothing to say', async () => {
  const { ctx, calls } = fakeCtx();
  const clip = { project_id: PROJECT, workspace_id: WS, route: 'clip', node: BOARD };
  const warnings = await assertStoryboardApproved(ctx, clip);
  assert.deepEqual(warnings.map(w => [w.code, w.board, w.route]), [['storyboard_not_approved', BOARD, 'clip']]);
  assert.match(warnings[0].message, /not approved yet/);
  assert.equal(calls.filter(c => c.action === 'storyboard_read').length, 1, 'the approval of the board is read');
  await assert.rejects(assertStoryboardApproved(ctx, clip, { strict: true }), err => err.message === 'storyboard_not_approved' && err.status === 409 && err.details.reason === 'not_approved');
  assert.deepEqual(await assertStoryboardApproved(ctx, { project_id: PROJECT, workspace_id: WS, route: 'cast_turnaround', node: BOARD }), []);
});

test('a board without its workspace is still a hard stop, advisory or not', async () => {
  const { ctx } = fakeCtx();
  await assert.rejects(assertStoryboardApproved(ctx, { project_id: PROJECT, route: 'clip', node: BOARD }), err => err.message === 'storyboard_not_approved' && err.details.reason === 'not_approved');
});

test('approveStoryboard with an open frame records the approval and returns frames_not_approved; the approval call is the repo storyboard_approve', async () => {
  const decisions = [{ item: frameItem(TP[0]), decision: 'redo' }, { item: frameItem(TP[1]), decision: 'keep' }];
  const { ctx, calls, boards } = fakeCtx({ decisions });
  const r = await approveStoryboard(ctx, { project_id: PROJECT, workspace_id: WS, board: BOARD });
  assert.deepEqual(r.warnings, [{ code: 'frames_not_approved', frames: [frameItem(TP[0])] }]);
  assert.equal(r.approved, true);
  const approval = calls.find(c => c.action === 'storyboard_approve');
  assert.deepEqual([approval.p.board, approval.p.workspace_id, approval.p.approved], [BOARD, WS, true]);
  assert.equal(boards.get(BOARD), true);
});

test('approveStoryboard shared-pool branch reads the board through boardInputs with the owner first', async () => {
  const seen = [];
  const boardInputs = async (owner, body) => { seen.push([owner, body]); return { time_points: TP.map(time_point => ({ time_point })) }; };
  const links = { [TP[0]]: [frameLink(TP[0])], [TP[1]]: [frameLink(TP[1])] };
  const { ctx, calls } = fakeCtx({ boardInputs, links });
  const r = await approveStoryboard(ctx, { project_id: PROJECT, workspace_id: WS, board: BOARD });
  assert.equal(seen.length, 1);
  assert.equal(seen[0][0], OWNER, 'the first argument is the owner');
  assert.deepEqual(seen[0][1], { project_id: PROJECT, workspace_id: WS, time_point: BOARD });
  assert.deepEqual([r.approved, r.frames, r.shared_pool, r.warnings], [true, 2, true, []]);
  assert.equal(calls.some(c => c.action === 'storyboard_approve' && c.p.approved === true), true);

  // A pooled frame with open problems is still approved, and named as frames_not_approved.
  const problem = { [TP[0]]: [frameLink(TP[0], { problems: ['blank'] })], [TP[1]]: [frameLink(TP[1])] };
  const pooled = fakeCtx({ boardInputs, links: problem });
  const again = await approveStoryboard(pooled.ctx, { project_id: PROJECT, workspace_id: WS, board: BOARD });
  assert.deepEqual(again.warnings, [{ code: 'frames_not_approved', frames: [frameItem(TP[0])] }]);
});

test('submitReview with a row left without a decision returns review_incomplete as a warning and records only what was decided', async () => {
  const { ctx, calls } = fakeCtx({ waves: [REFERENCES], jobs: [JOB_JULIE, JOB_EVAN] });
  const r = await submitReview(ctx, { project_id: PROJECT, wave_id: REFERENCES.wave_id, decisions: [{ item: 'job_julie', decision: 'keep' }] });
  assert.deepEqual(r.warnings, [{ code: 'review_incomplete', missing: ['job_evan'] }]);
  assert.equal(r.redo, null);
  const recorded = calls.find(c => c.action === 'review_record');
  assert.deepEqual(recorded.p.decisions.map(d => d.item), ['job_julie']);
});

test('a redo of a cast_turnaround row with a note: the redo wave item carries redo_note, and waveItemRequest returns it', async () => {
  const { ctx, calls } = fakeCtx({ waves: [REFERENCES], jobs: [JOB_JULIE, JOB_EVAN] });
  const r = await submitReview(ctx, { project_id: PROJECT, wave_id: REFERENCES.wave_id, decisions: [
    { item: 'job_julie', decision: 'redo', note: 'Scar on the left.' }, { item: 'job_evan', decision: 'keep' }] });
  const request = calls.find(c => c.action === 'request').p;
  assert.equal(request.wave, 'references');
  assert.equal(request.items.length, 1);
  assert.equal(request.items[0].key, JULIE.key);
  assert.equal(request.items[0].redo_note, 'Scar on the left.');
  assert.equal(r.redo.state, 'pending_approval', 'the redo waits for its approval');
  const req = await waveItemRequest(ctx, { project_id: PROJECT, wave_id: r.redo.wave_id, item_key: JULIE.key });
  assert.equal(req.redo_note, 'Scar on the left.');
  assert.equal(req.route, 'cast_turnaround');
  assert.deepEqual(r.warnings, []);
});

test('a redo with no note carries no redo_note on its item', async () => {
  const { ctx, calls } = fakeCtx({ waves: [REFERENCES], jobs: [JOB_JULIE, JOB_EVAN] });
  await submitReview(ctx, { project_id: PROJECT, wave_id: REFERENCES.wave_id, decisions: [
    { item: 'job_julie', decision: 'redo' }, { item: 'job_evan', decision: 'keep' }] });
  const request = calls.find(c => c.action === 'request').p;
  assert.equal('redo_note' in request.items[0], false);
});

test('assertStyleConfirmed returns advisory warnings for a missing style or story; both set has none; Story Atom down still throws', async () => {
  const none = await assertStyleConfirmed(fakeCtx({ graph: { style_ref: null } }).ctx, PROJECT, WS);
  assert.deepEqual(none.map(w => [w.code, w.reason]), [['style_not_confirmed', 'style_not_confirmed']]);
  const story = await assertStyleConfirmed(fakeCtx({ graph: { style_ref: 'media_style_0001', story_confirmed: false } }).ctx, PROJECT, WS);
  assert.deepEqual(story.map(w => [w.code, w.reason]), [['story_not_confirmed', 'story_not_confirmed']]);
  assert.deepEqual(await assertStyleConfirmed(fakeCtx().ctx, PROJECT, WS), []);
  const down = { owner: OWNER, repo: {}, storyAtom: { graphFields: async () => { throw new Error('story_atom_unavailable'); } } };
  await assert.rejects(assertStyleConfirmed(down, PROJECT, WS), err => err.message === 'story_atom_unavailable');
});

test('inspectBoardManifest: an underfilled trailer board returns a BOARD_UNDERFILLED warning and an underfilled_warning line', () => {
  const out = inspectBoardManifest({
    node: 'time_point_0074',
    workspace_output: 'trailer',
    scene_time_points_count: 4,
    time_points: [{ time_point: 'time_point_0074', action: 'Milo bumps the tap.' }, { time_point: 'time_point_0076', action: 'Evan shuts the tap.' }],
  });
  assert.deepEqual(out.warnings, [{ code: 'BOARD_UNDERFILLED', board: 'time_point_0074', cells_filled: 2, expected_cells: 4, time_points: ['time_point_0074', 'time_point_0076'] }]);
  assert.deepEqual(out.board_warnings, { underfilled_warning: ['time_point_0074 has 2 of 4 cells'] });
  const allowed = inspectBoardManifest({ node: 'time_point_0074', workspace_output: 'trailer', scene_time_points_count: 4, allow_underfilled: true,
    time_points: [{ time_point: 'time_point_0074', action: 'a' }] });
  assert.equal('warnings' in allowed, false);
});

test('assertCastSheets returns a CAST_SHEET_MISSING warning naming who has no sheet; a complete board returns none', () => {
  const warnings = assertCastSheets({ node: BOARD, cast: [
    { node: 'character_julie', name: 'Julie', sheet: 'skip' }, { node: 'character_evan', name: 'Evan', sheet: 'yes' }] });
  assert.deepEqual(warnings.map(w => [w.code, w.cast, w.board]), [['CAST_SHEET_MISSING', [{ node: 'character_evan', name: 'Evan' }], BOARD]]);
  assert.match(warnings[0].message, /Evan/);
  assert.deepEqual(assertCastSheets({ node: BOARD, cast: [{ node: 'character_julie', name: 'Julie', sheet: 'media_' + 'a'.repeat(32) }] }), []);
});
