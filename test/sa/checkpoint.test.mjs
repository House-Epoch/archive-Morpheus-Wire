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

test('a returning agent sees repairs still owed from an earlier submit', async () => {
  const { store, project_id, r } = await submitWithRejection();
  assert.equal(r.rejected.length, 1);
  // fresh agent: only story_atom_next, no memory of the reply above
  const resumed = await issueJob(store, project_id);
  assert.equal(resumed.pending_repairs.count, 1);
  assert.equal(resumed.pending_repairs.flags[0].node, 'time_point_0001');
  assert.match(resumed.instructions, /REPAIRS OWED: 1 rejected entry/);
  // repair it: the flag closes and the owed list disappears
  await changeGraph(store, { project_id, forms: { locations: [{ name: 'Lane', time_points: ['time_point_0001'] }], time_point: [{ time_point: 'time_point_0001', location: 'Lane', cast: ['Mei'] }] } });
  const after = await issueJob(store, project_id);
  assert.equal(after.pending_repairs, undefined);
  assert.doesNotMatch(after.instructions, /REPAIRS OWED/);
});

test('the last submit receipt survives a lost reply, and a resubmit gets it back instead of a bare refusal', async () => {
  const { store, project_id, job, r } = await submitWithRejection();
  const resumed = await issueJob(store, project_id);
  assert.equal(resumed.last_submit.job, job.job);
  assert.equal(resumed.last_submit.written, r.written);
  assert.equal(resumed.last_submit.rejected_total, 1);
  assert.equal(resumed.last_submit.rejected[0].time_point, 'time_point_0001');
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
