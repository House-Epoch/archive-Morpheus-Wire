// A batch save (Time Graph "save all"): one submit, one bulk apply. The gate is relative: a save of twice the rows must take
// less than 3x the CPU time of the smaller save. CPU time of this process, not wall time, because other test files run in
// parallel processes and inflate wall time under load (a wall-clock ratio flaked at 3.6x while the work is linear). The
// small and large saves are interleaved and each keeps no store after its run, so both see the same heap; the figure
// is the best of five runs after a warm-up. The wall time has a generous absolute cap as a backstop.
import test from 'node:test';
import assert from 'node:assert/strict';
import { submitJob, currentJob } from '../../service/sa/pass.mjs';
import { loadGraph } from '../../service/sa/validator.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createCommitStore } from '../../service/sa/store/commit.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const SMALL = 605, BIG = 1210;
const CAP_MS = 10000;      // absolute wall-clock backstop per save (measured: about 1 s at most on either store)
const RATIO = 3;           // BIG rows must take less than RATIO x the SMALL CPU time
const tp = i => `time_point_${String(i).padStart(4, '0')}`;

// three nodes per time point: one character, one location, one action
const formsFor = n => {
  const forms = { characters: [], locations: [], action: [] };
  for (let i = 1; i <= n; i++) {
    forms.characters.push({ name: `Person ${i}`, appearance: `look ${i}`, time_points: [tp(i)] });
    forms.locations.push({ name: `Place ${i}`, interior_exterior: 'interior', time_points: [tp(i)] });
    forms.action.push({ name: `beat ${i}`, time_points: [tp(i)] });
  }
  return forms;
};

// One save of n time points on a fresh store. Returns what the test checks and the wall and CPU time of the submit only.
async function saveOnce(n, commit) {
  const base = createMemoryStore();
  const store = commit ? createCommitStore({ base, log: () => {} }) : base;
  const { project_id } = await projectWithTimePoints(n, store);
  const job = await currentJob(store, project_id);
  const t0 = performance.now(), c0 = process.cpuUsage();
  const reply = await submitJob(store, { project_id, job: job.job, forms: formsFor(n), written_by: 'test', all_windows: true });
  const cpu = process.cpuUsage(c0), ms = performance.now() - t0, cpuMs = (cpu.user + cpu.system) / 1000;
  // let a commit-store applier finish before the test ends
  for (let i = 0; i < 500 && store.busy?.(project_id); i++) await new Promise(r => setTimeout(r, 10));
  const nodes = (await loadGraph(store, project_id)).nodes.size;
  return { reply, nodes, ms, cpuMs };
}

for (const commit of [false, true]) {
  const label = commit ? 'commit store' : 'memory store';

  test(`a ${SMALL}-point batch save is one submit that writes every row, under ${CAP_MS} ms (${label})`, async () => {
    const { reply, nodes, ms } = await saveOnce(SMALL, commit);
    assert.equal(reply.accepted, true);
    assert.equal(reply.batch, true);
    assert.equal(reply.saved, SMALL);
    assert.deepEqual(reply.progress, { done: SMALL, of: SMALL });
    assert.deepEqual(reply.rejected, []);
    assert.equal(nodes, 3 * SMALL);
    assert.ok(ms < CAP_MS, `batch save took ${Math.round(ms)} ms, cap ${CAP_MS} ms`);
  });

  test(`a ${BIG}-point batch save takes less than ${RATIO}x the ${SMALL}-point save and under ${CAP_MS} ms (${label})`, async () => {
    await saveOnce(SMALL, commit);   // warm-up, not measured
    const small = [], big = [];
    for (let i = 0; i < 5; i++) {
      small.push(await saveOnce(SMALL, commit));
      big.push(await saveOnce(BIG, commit));
    }
    for (const r of big) { assert.equal(r.reply.saved, BIG); assert.equal(r.nodes, 3 * BIG); }
    const minOf = (runs, key) => Math.min(...runs.map(r => r[key]));
    const smallCpu = minOf(small, 'cpuMs'), bigCpu = minOf(big, 'cpuMs'), bigWall = minOf(big, 'ms');
    const detail = `${BIG} rows ${Math.round(bigCpu)} ms CPU (${Math.round(bigWall)} ms wall), ${SMALL} rows ${Math.round(smallCpu)} ms CPU`;
    assert.ok(bigCpu < RATIO * smallCpu, `not linear: ${detail}, limit ${RATIO}x`);
    assert.ok(bigWall < CAP_MS, `${detail}, wall cap ${CAP_MS} ms`);
  });
}
