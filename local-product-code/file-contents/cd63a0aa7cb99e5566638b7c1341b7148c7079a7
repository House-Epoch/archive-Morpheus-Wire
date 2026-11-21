// A batch save (Time Graph "save all"): one submit, one bulk apply. The gate is relative: a save of twice the rows must take
// less than 3x the time of the smaller save. The measure is WALL time of submitJob plus the wait until the store is idle
// (the commit-store applier has finished), not CPU time. CPU time was tried first and flaked at 3.0x to 3.6x when run
// alone: process CPU includes the background applier and its GC, which varies run to run, while the wall-clock growth
// was about 2.06x. The small and large saves are interleaved and each save runs on a fresh store, so both see the same
// heap. The figure is the median of seven runs after a warm-up, which damps single slow runs. The wall time also has a
// generous absolute cap as a backstop.
import test from 'node:test';
import assert from 'node:assert/strict';
import { submitJob, currentJob } from '../../service/sa/pass.mjs';
import { loadGraph } from '../../service/sa/validator.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createCommitStore } from '../../service/sa/store/commit.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const SMALL = 605, BIG = 1210;
const CAP_MS = 10000;      // absolute wall-clock backstop per save (measured: about 1 s at most on either store)
const RATIO = 3;           // BIG rows must take less than RATIO x the SMALL median wall time
const RUNS = 7;            // measured runs per size, after one warm-up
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

// One save of n time points on a fresh store. Returns what the test checks and the wall time of the submit plus the
// wait for the store to go idle.
async function saveOnce(n, commit) {
  const base = createMemoryStore();
  const store = commit ? createCommitStore({ base, log: () => {} }) : base;
  const { project_id } = await projectWithTimePoints(n, store);
  const job = await currentJob(store, project_id);
  const t0 = performance.now();
  const reply = await submitJob(store, { project_id, job: job.job, forms: formsFor(n), written_by: 'test', all_windows: true });
  // let a commit-store applier finish before the clock stops and before the test ends
  for (let i = 0; i < 500 && store.busy?.(project_id); i++) await new Promise(r => setTimeout(r, 10));
  const ms = performance.now() - t0;
  const nodes = (await loadGraph(store, project_id)).nodes.size;
  return { reply, nodes, ms };
}

const median = values => {
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
};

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

  test(`a ${BIG}-point batch save takes less than ${RATIO}x the ${SMALL}-point save and under ${CAP_MS} ms (${label})`, async t => {
    await saveOnce(SMALL, commit);   // warm-up, not measured
    const small = [], big = [];
    for (let i = 0; i < RUNS; i++) {
      small.push(await saveOnce(SMALL, commit));
      big.push(await saveOnce(BIG, commit));
    }
    for (const r of big) { assert.equal(r.reply.saved, BIG); assert.equal(r.nodes, 3 * BIG); }
    const smallMs = median(small.map(r => r.ms)), bigMs = median(big.map(r => r.ms));
    const detail = `${BIG} rows median ${Math.round(bigMs)} ms wall, ${SMALL} rows median ${Math.round(smallMs)} ms wall`;
    t.diagnostic(`${label}: ${detail}, ratio ${(bigMs / smallMs).toFixed(2)}x`);
    assert.ok(bigMs < RATIO * smallMs, `not linear: ${detail}, limit ${RATIO}x`);
    assert.ok(bigMs < CAP_MS, `${detail}, wall cap ${CAP_MS} ms`);
  });
}
