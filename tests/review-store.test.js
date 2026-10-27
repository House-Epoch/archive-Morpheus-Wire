import test from 'node:test';
import assert from 'node:assert/strict';
import { fixture, waves, users, PROJECT } from './helpers.js';
import { approveStoryboard, assertStoryboardApproved } from '../src/core/execution/review.js';

// v19: the review decisions and storyboard approvals behind the wave gateway (review_record, review_read,
// storyboard_approve, storyboard_read), on the real migrations. An approved storyboard reaches the video gate.

const WS = 'workspace_trailer', BOARD = 'time_block_0001';
const item = { key: 'character_julie:cast_turnaround', node: 'character_julie', route: 'cast_turnaround', model: 'seedream_5_flash', credits: 1, max_jobs: 2 };
async function approvedWave(db, owner = users[0], tag = 'a') {
  const w = await waves(db, 'request', { project_id: PROJECT, workspace_id: WS, wave: 'references', items: [item], idempotency_key: 'wave-review-' + tag }, owner);
  await db.query('select public.mwcp_wave_approve($1,$2,$3,$4)', [owner, w.wave_id, w.manifest_hash, w.version]);
  return w;
}
const repoOf = db => ({ wave: (owner, action, p) => waves(db, action, p, owner) });

test('review_record keeps every decision; review_read answers the latest one per item of the workspace', async t => {
  const db = await fixture(); t.after(() => db.close());
  const w = await approvedWave(db);
  const first = await waves(db, 'review_record', { project_id: PROJECT, workspace_id: WS, wave_id: w.wave_id, redo_wave_id: null,
    decisions: [{ item: BOARD + ':time_point_0001', decision: 'redo', note: 'too dark' }, { item: BOARD + ':time_point_0002', decision: 'keep' }] });
  assert.equal(first.recorded, 2);
  await waves(db, 'review_record', { project_id: PROJECT, workspace_id: WS, wave_id: w.wave_id, decisions: [{ item: BOARD + ':time_point_0001', decision: 'keep' }] });
  const { decisions } = await waves(db, 'review_read', { project_id: PROJECT, workspace_id: WS });
  assert.deepEqual(decisions.map(d => [d.item, d.decision, d.wave_id]), [[BOARD + ':time_point_0001', 'keep', w.wave_id], [BOARD + ':time_point_0002', 'keep', w.wave_id]]);
  const kept = (await db.query('select count(*)::int n from public.mwcp_review_decisions')).rows[0].n;
  assert.equal(kept, 3, 'nothing is deleted: the earlier redo is still stored');
  assert.deepEqual((await waves(db, 'review_read', { project_id: PROJECT, workspace_id: WS }, users[1])).decisions, [], 'another person reads none of it');
});

test('review_record refuses a wave of another person or workspace, and a bad decision', async t => {
  const db = await fixture(); t.after(() => db.close());
  const w = await approvedWave(db);
  const record = (p, owner) => waves(db, 'review_record', { project_id: PROJECT, workspace_id: WS, wave_id: w.wave_id, decisions: [{ item: 'job_x', decision: 'keep' }], ...p }, owner);
  await assert.rejects(record({}, users[1]), /not_found/);
  await assert.rejects(record({ workspace_id: 'workspace_other' }), /not_found/);
  await assert.rejects(record({ decisions: [{ item: 'job_x', decision: 'maybe' }] }), /check constraint|violates/);
  await assert.rejects(record({ decisions: [] }), /invalid_request/);
});

test('storyboard_read is false until approved; the latest approval wins', async t => {
  const db = await fixture(); t.after(() => db.close());
  const read = () => waves(db, 'storyboard_read', { project_id: PROJECT, workspace_id: WS, board: BOARD });
  assert.equal((await read()).approved, false);
  await waves(db, 'storyboard_approve', { project_id: PROJECT, workspace_id: WS, board: BOARD, approved: true });
  assert.equal((await read()).approved, true);
  await waves(db, 'storyboard_approve', { project_id: PROJECT, workspace_id: WS, board: BOARD, approved: false });
  assert.equal((await read()).approved, false);
  assert.equal((await waves(db, 'storyboard_read', { project_id: PROJECT, workspace_id: 'workspace_other', board: BOARD })).approved, false, 'one workspace, one approval');
  await assert.rejects(waves(db, 'storyboard_approve', { project_id: PROJECT, workspace_id: WS, board: BOARD, approved: 'yes' }), /invalid_request/);
});

test('the other wave actions still answer through the gateway', async t => {
  const db = await fixture(); t.after(() => db.close());
  const w = await approvedWave(db);
  assert.equal((await waves(db, 'read', { project_id: PROJECT, wave_id: w.wave_id })).wave_id, w.wave_id);
  await assert.rejects(waves(db, 'nonsense', { project_id: PROJECT }), /unknown_action/);
});

test('an approved storyboard reaches the video gate: kept frames, approveStoryboard, then the clip passes assertStoryboardApproved', async t => {
  const db = await fixture(); t.after(() => db.close());
  const ctx = { owner: users[0], repo: repoOf(db) };
  const clip = { project_id: PROJECT, workspace_id: WS, route: 'clip', node: BOARD, inputs: [] };
  await assert.rejects(assertStoryboardApproved(ctx, clip), err => err.message === 'storyboard_not_approved');
  const w = await approvedWave(db);
  await waves(db, 'review_record', { project_id: PROJECT, workspace_id: WS, wave_id: w.wave_id,
    decisions: ['time_point_0001', 'time_point_0002'].map(tp => ({ item: BOARD + ':' + tp, decision: 'keep' })) });
  assert.deepEqual(await approveStoryboard(ctx, { project_id: PROJECT, workspace_id: WS, board: BOARD }), { project_id: PROJECT, workspace_id: WS, board: BOARD, approved: true, frames: 2 });
  await assertStoryboardApproved(ctx, clip);
  await assertStoryboardApproved(ctx, { ...clip, route: 'clip_extend' });
});
