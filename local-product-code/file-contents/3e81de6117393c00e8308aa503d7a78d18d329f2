// D-parallel sender: every open extract window goes out at once (capped by parallel), a 429 retries that window only,
// each window commits as its answer lands, and Story Atom merges once the last one is in.
import test from 'node:test';
import assert from 'node:assert/strict';
import { sendExtractWindows, backoffMs } from '../../service/sa/extract-fanout.mjs';
import { issueJob, submitJob } from '../../service/sa/pass.mjs';
import { loadGraph } from '../../service/sa/validator.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const firstTp = job => job.replace(/^extract_/, '');
const harness = async (n, { failOn = {}, delay = () => 1 } = {}) => {
  const { store, project_id } = await projectWithTimePoints(n);
  const job = await issueJob(store, project_id);
  const calls = new Map(), events = [], waits = [];
  let live = 0, peak = 0;
  const answer = async ({ job: w }) => {
    calls.set(w, (calls.get(w) || 0) + 1);
    live++; peak = Math.max(peak, live);
    try {
      await new Promise(r => setTimeout(r, delay(w)));
      const f = failOn[w]?.(calls.get(w));
      if (f) throw f;
      return { characters: [{ name: 'Mei', time_points: [firstTp(w)] }] };
    } finally { live--; }
  };
  const run = opts => sendExtractWindows({ job, source: async w => `[${firstTp(w)}] text`, answer, submit: (w, forms) => submitJob(store, { project_id, job: w, forms }),
    report: e => events.push(e), sleep: async ms => { waits.push(ms); }, ...opts });
  return { store, project_id, job, calls, events, waits, run, peak: () => peak };
};

test('all windows at once by default; the last submit merges and the pass moves to cleanup', async () => {
  const h = await harness(16);
  const r = await h.run();
  assert.equal(h.peak(), 4);                                       // 16 points / 4 = 4 windows, all in flight together
  assert.ok(r.windows.every(w => w.ok && w.attempts === 1));
  assert.equal(r.merged.next.stage, 'cleanup');
  const mei = [...(await loadGraph(h.store, h.project_id)).nodes.values()].filter(n => n.kind === 'characters');
  assert.deepEqual(mei.map(n => [n.id, n.time_points.length]), [['character_mei', 4]]);
  assert.equal(h.events.filter(e => e.state === 'submitted').length, 4);
});

test('the cap holds the pool at SA_EXTRACT_PARALLEL', async () => {
  const h = await harness(24);
  const r = await h.run({ parallel: 2 });
  assert.equal(h.peak(), 2);
  assert.equal(r.windows.length, 6);
  assert.ok(r.merged);
});

test('a 429 backs off and retries that window only', async () => {
  const limited = 'extract_time_point_0005';
  const h = await harness(12, { failOn: { [limited]: n => (n <= 2 ? Object.assign(new Error('rate limited'), { status: 429, ...(n === 2 ? { retryAfterMs: 7000 } : {}) }) : null) } });
  const r = await h.run({ backoff: { baseWaitMs: 1000, jitterMs: 0 } });
  assert.deepEqual([...h.calls.entries()].sort(), [['extract_time_point_0001', 1], [limited, 3], ['extract_time_point_0009', 1]]);
  assert.deepEqual(h.waits, [1000, 7000]);                        // exponential first, then the server's retry-after
  assert.deepEqual(h.events.filter(e => e.state === 'rate_limited').map(e => e.job), [limited, limited]);
  assert.ok(r.windows.every(w => w.ok));
  assert.ok(r.merged);
});

test('a failed window is reported and the rest still commit; no merge until it is resent', async () => {
  const bad = 'extract_time_point_0005';
  const h = await harness(12, { failOn: { [bad]: () => new Error('model down') } });
  const r = await h.run();
  assert.deepEqual(r.windows.filter(w => !w.ok).map(w => w.job), [bad]);
  assert.equal(r.merged, null);
  const next = await issueJob(h.store, h.project_id);
  assert.deepEqual([next.stage, next.job, next.windows.open], ['extract', bad, [bad]]);
});

test('backoffMs: retry-after wins, else exponential, capped', () => {
  const o = { baseWaitMs: 1000, maxWaitMs: 60000, jitterMs: 0 };
  assert.equal(backoffMs({ retryAfterMs: 2500 }, 3, o), 2500);
  assert.equal(backoffMs({}, 0, o), 1000);
  assert.equal(backoffMs({}, 3, o), 8000);
  assert.equal(backoffMs({}, 10, o), 60000);
});
