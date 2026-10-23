// Checkpoint: an agent that returns after an interruption (dead host, compacted context, lost reply)
// must see the repairs it still owes and the receipt of its last submit, not only the next job.
import test from 'node:test';
import assert from 'node:assert/strict';
import { issueJob, submitJob, changeGraph } from '../../service/sa/pass.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

async function submitWithRejection() {
  const x = await projectWithTimePoints(3);
  const job = await issueJob(x.store, x.project_id);
  const r = await submitJob(x.store, { project_id: x.project_id, job: job.job, forms: {
    characters: [{ name: 'Mei', time_points: ['time_point_0001'] }],
    time_point: [{ time_point: 'time_point_0001', location: 'Nowhere House', cast: ['Mei'] }],
  } });
  return { ...x, job, r };
}

test('nothing in the submit is rejected: the unresolved location is kept as text on a notes node', async () => {
  const { store, project_id, r } = await submitWithRejection();
  assert.deepEqual(r.rejected, []);
  assert.deepEqual(r.rejected_kinds, []);
  const resumed = await issueJob(store, project_id);
  assert.equal(resumed.pending_repairs, undefined);
  const notes = (await store.list('sa_nodes', { project_id })).find(n => n.name === 'time_point_0001 notes');
  assert.equal(notes.fields.notes, 'location: Nowhere House');
  assert.deepEqual(notes.time_points, ['time_point_0001']);
});

test('a returning agent sees repairs still owed from a refused retirement', async () => {
  const { store, project_id } = await submitWithRejection();
  const refused = await changeGraph(store, { project_id, forms: { node_retire: [{ node: 'character_mei', expected_version: 1, reason: 'test', time_points: ['time_point_0001'] }] } });
  assert.equal(refused.rejected.length, 1);
  // fresh agent: only story_atom_next, no memory of the reply above
  const resumed = await issueJob(store, project_id);
  assert.equal(resumed.pending_repairs.count, 1);
  assert.equal(resumed.pending_repairs.flags[0].node, 'character_mei');
  assert.doesNotMatch(resumed.instructions, /REPAIRS OWED/);
  // answer it: the flag closes and the owed list disappears
  await changeGraph(store, { project_id, forms: { flag: [{ flag: resumed.pending_repairs.flags[0].flag, status: 'resolved' }] } });
  const after = await issueJob(store, project_id);
  assert.equal(after.pending_repairs, undefined);
});

test('the last submit receipt survives a lost reply, and a resubmit gets it back instead of a bare refusal', async () => {
  const { store, project_id, job, r } = await submitWithRejection();
  const resumed = await issueJob(store, project_id);
  assert.equal(resumed.last_submit.job, job.job);
  assert.equal(resumed.last_submit.written, r.written);
  assert.equal(resumed.last_submit.rejected_total, 0);
  const nodesBefore = await store.list('sa_nodes', { project_id });
  const again = await submitJob(store, { project_id, job: job.job, forms: { characters: [{ name: 'Mei', time_points: ['time_point_0001'] }] } });
  assert.equal(again.accepted, false);
  assert.equal(again.already_applied, true);
  assert.equal(again.last_submit.job, job.job);
  assert.match(again.problem, /already applied/);
  assert.deepEqual(await store.list('sa_nodes', { project_id }), nodesBefore);   // nothing written twice
  assert.equal(again.next.job, resumed.job);
});

test('a clean run carries no owed repairs, and nested next jobs do not repeat the receipt', async () => {
  const x = await projectWithTimePoints(3);
  const first = await issueJob(x.store, x.project_id);
  assert.equal(first.pending_repairs, undefined);
  assert.equal(first.last_submit, undefined);
  const r = await submitJob(x.store, { project_id: x.project_id, job: first.job, forms: { characters: [{ name: 'Lin', time_points: ['time_point_0001'] }] } });
  assert.deepEqual(r.rejected, []);
  assert.equal(r.next.last_submit, undefined);
  assert.equal(r.next.pending_repairs, undefined);
  assert.equal((await issueJob(x.store, x.project_id)).last_submit.job, first.job);
});
