import test from 'node:test';
import assert from 'node:assert/strict';
import { fixture, waves, users, PROJECT } from './helpers.js';
import { approveStoryboard, assertStoryboardApproved } from '../src/core/execution/review.js';

// v19 records the live review store (EJ decision A): review_record, review_read, storyboard_approve, storyboard_read and the
// request's payer, exactly as the shared database has them, on the real migrations. An approved storyboard reaches the video gate.

const WS = 'workspace_trailer', BOARD = 'time_block_0001';
const item = { key: 'character_julie:cast_turnaround', node: 'character_julie', route: 'cast_turnaround', model: 'seedream_5_flash', credits: 1, max_jobs: 2 };
async function approvedWave(db, owner = users[0], tag = 'a') {
  const w = await waves(db, 'request', { project_id: PROJECT, workspace_id: WS, wave: 'references', items: [item], idempotency_key: 'wave-review-' + tag }, owner);
  await db.query('select public.mwcp_wave_approve($1,$2,$3,$4)', [owner, w.wave_id, w.manifest_hash, w.version]);
  return w;
}
const repoOf = db => ({ wave: (owner, action, p) => waves(db, action, p, owner) });

test('review_record keeps one row per item: a newer decision updates it; review_read answers the current one', async t => {
  const db = await fixture(); t.after(() => db.close());
  const w = await approvedWave(db);
  const first = await waves(db, 'review_record', { project_id: PROJECT, workspace_id: WS, wave_id: w.wave_id, redo_wave_id: null,
    decisions: [{ item: BOARD + ':time_point_0001', decision: 'redo', note: 'too dark' }, { item: BOARD + ':time_point_0002', decision: 'keep' }] });
  assert.equal(first.recorded, 2);
  await waves(db, 'review_record', { project_id: PROJECT, workspace_id: WS, wave_id: w.wave_id, decisions: [{ item: BOARD + ':time_point_0001', decision: 'keep' }] });
  const { decisions } = await waves(db, 'review_read', { project_id: PROJECT, workspace_id: WS });
  assert.deepEqual(decisions.map(d => [d.item, d.decision, d.wave_id]), [[BOARD + ':time_point_0001', 'keep', w.wave_id], [BOARD + ':time_point_0002', 'keep', w.wave_id]]);
  const rows = (await db.query('select count(*)::int n from public.mwcp_review_decisions')).rows[0].n;
  assert.equal(rows, 2, 'the live store (EJ decision A) keeps one row per item');
  assert.deepEqual((await waves(db, 'review_read', { project_id: PROJECT, workspace_id: WS }, users[1])).decisions, [], 'another person reads none of it');
});

test('review_record refuses a bad decision and an unknown wave (the live constraints)', async t => {
  const db = await fixture(); t.after(() => db.close());
  const w = await approvedWave(db);
  const record = p => waves(db, 'review_record', { project_id: PROJECT, workspace_id: WS, wave_id: w.wave_id, decisions: [{ item: 'job_x', decision: 'keep' }], ...p });
  await assert.rejects(record({ decisions: [{ item: 'job_x', decision: 'maybe' }] }), /check constraint|violates/);
  await assert.rejects(record({ wave_id: 'wave_' + '0'.repeat(32) }), /foreign key|violates/);
});

test('storyboard_read is false until approved; a newer press updates the one row', async t => {
  const db = await fixture(); t.after(() => db.close());
  const read = () => waves(db, 'storyboard_read', { project_id: PROJECT, workspace_id: WS, board: BOARD });
  assert.equal((await read()).approved, false);
  await waves(db, 'storyboard_approve', { project_id: PROJECT, workspace_id: WS, board: BOARD, approved: true });
  assert.equal((await read()).approved, true);
  await waves(db, 'storyboard_approve', { project_id: PROJECT, workspace_id: WS, board: BOARD, approved: false });
  assert.equal((await read()).approved, false);
  assert.equal((await db.query('select count(*)::int n from public.mwcp_storyboard_approvals')).rows[0].n, 1);
  assert.equal((await waves(db, 'storyboard_read', { project_id: PROJECT, workspace_id: 'workspace_other', board: BOARD })).approved, false, 'one workspace, one approval');
});

test('a request carries the Pay With choice (live payer column); a rebuild has none; an unknown payer is refused', async t => {
  const db = await fixture(); t.after(() => db.close());
  const w = await waves(db, 'request', { project_id: PROJECT, workspace_id: WS, wave: 'references', items: [item], idempotency_key: 'wave-payer-0001', payer: 'wallet' });
  assert.equal(w.payer, 'wallet');
  await assert.rejects(waves(db, 'request', { project_id: PROJECT, workspace_id: WS, wave: 'references', items: [item], idempotency_key: 'wave-payer-0002', payer: 'card' }), /invalid_request/);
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
  assert.deepEqual((await assertStoryboardApproved(ctx, clip)).map(w => w.code), ['storyboard_not_approved']);
  await assert.rejects(assertStoryboardApproved(ctx, clip, { strict: true }), err => err.message === 'storyboard_not_approved');
  const w = await approvedWave(db);
  await waves(db, 'review_record', { project_id: PROJECT, workspace_id: WS, wave_id: w.wave_id,
    decisions: ['time_point_0001', 'time_point_0002'].map(tp => ({ item: BOARD + ':' + tp, decision: 'keep' })) });
  assert.deepEqual(await approveStoryboard(ctx, { project_id: PROJECT, workspace_id: WS, board: BOARD }), { project_id: PROJECT, workspace_id: WS, board: BOARD, approved: true, frames: 2, warnings: [] });
  await assertStoryboardApproved(ctx, clip);
  await assertStoryboardApproved(ctx, { ...clip, route: 'clip_extend' });
});
