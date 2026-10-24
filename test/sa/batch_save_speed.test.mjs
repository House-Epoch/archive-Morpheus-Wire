// A 605-time-point batch save (Time Graph "save all"): one submit, one bulk apply, well under the apply timeout on the test store.
import test from 'node:test';
import assert from 'node:assert/strict';
import { submitJob, currentJob } from '../../service/sa/pass.mjs';
import { loadGraph } from '../../service/sa/validator.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createCommitStore } from '../../service/sa/store/commit.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const N = 605;
const LIMIT_MS = 5000;   // stated bound on the test store (measured: about 1 s in memory, about 2 s through the commit store)
const tp = i => `time_point_${String(i).padStart(4, '0')}`;

// three nodes per time point: one character, one location, one action
const formsForAll = () => {
  const forms = { characters: [], locations: [], action: [] };
  for (let i = 1; i <= N; i++) {
    forms.characters.push({ name: `Person ${i}`, appearance: `look ${i}`, time_points: [tp(i)] });
    forms.locations.push({ name: `Place ${i}`, interior_exterior: 'interior', time_points: [tp(i)] });
    forms.action.push({ name: `beat ${i}`, time_points: [tp(i)] });
  }
  return forms;
};

for (const commit of [false, true]) {
  test(`a ${N}-point batch save is one submit and finishes under ${LIMIT_MS} ms (${commit ? 'commit store' : 'memory store'})`, async () => {
    const base = createMemoryStore();
    const store = commit ? createCommitStore({ base, log: () => {} }) : base;
    const { project_id } = await projectWithTimePoints(N, store);
    const job = await currentJob(store, project_id);
    const t0 = Date.now();
    const reply = await submitJob(store, { project_id, job: job.job, forms: formsForAll(), written_by: 'test', all_windows: true });
    const ms = Date.now() - t0;
    assert.equal(reply.accepted, true);
    assert.equal(reply.batch, true);
    assert.equal(reply.saved, N);
    assert.deepEqual(reply.progress, { done: N, of: N });
    assert.deepEqual(reply.rejected, []);
    const graph = await loadGraph(store, project_id);
    assert.equal(graph.nodes.size, 3 * N);
    assert.ok(ms < LIMIT_MS, `batch save took ${ms} ms, limit ${LIMIT_MS} ms`);
    // let a commit-store applier finish before the test ends
    for (let i = 0; i < 500 && store.busy?.(project_id); i++) await new Promise(r => setTimeout(r, 10));
  });
}
