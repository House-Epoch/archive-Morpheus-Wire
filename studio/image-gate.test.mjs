// The process image gate (Nik 2026-10-29): at most 6 image generations at once, starts at least 10 s apart, first come first
// served. A fake clock drives the spacing; no request leaves the process.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createImageGate, IMAGE_GATE_DEFAULTS } from './image-gate.mjs';

// A fake clock: sleep(ms) moves time forward at once.
function clock() {
  let t = 0;
  return { now: () => t, sleep: ms => { t += ms; return Promise.resolve(); }, get t() { return t; } };
}
const deferred = () => { let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b; }); return { promise, resolve, reject }; };
const tick = () => new Promise(resolve => setImmediate(resolve));

test('defaults: 6 in flight, 10 s between starts', () => {
  assert.equal(IMAGE_GATE_DEFAULTS.maxInFlight, 6);
  assert.equal(IMAGE_GATE_DEFAULTS.minStartMs, 10000);
});

test('starts are at least minStartMs apart, in arrival order', async () => {
  const c = clock(), starts = [];
  const gate = createImageGate({ maxInFlight: 6, minStartMs: 10000, now: c.now, sleep: c.sleep });
  await Promise.all(Array.from({ length: 4 }, (_, i) => gate.run(async () => { starts.push([i, c.t]); })));
  assert.deepEqual(starts, [[0, 0], [1, 10000], [2, 20000], [3, 30000]]);
});

test('never more than maxInFlight at once; a finished one frees its slot', async () => {
  const c = clock();
  const gate = createImageGate({ maxInFlight: 6, minStartMs: 10000, now: c.now, sleep: c.sleep });
  const jobs = Array.from({ length: 9 }, () => deferred());
  const runs = jobs.map(j => gate.run(() => j.promise));
  for (let i = 0; i < 20; i++) await tick();
  assert.equal(gate.stats().in_flight, 6);
  assert.equal(gate.stats().queued, 3);
  jobs[0].resolve('a');
  assert.equal(await runs[0], 'a');
  for (let i = 0; i < 20; i++) await tick();
  assert.equal(gate.stats().in_flight, 6);
  assert.equal(gate.stats().queued, 2);
  jobs.forEach(j => j.resolve('x'));
  await Promise.all(runs);
  assert.equal(gate.stats().peak_in_flight, 6);
  assert.equal(gate.stats().started, 9);
});

test('a failed generation rejects its own caller and frees its slot', async () => {
  const c = clock();
  const gate = createImageGate({ maxInFlight: 1, minStartMs: 0, now: c.now, sleep: c.sleep });
  await assert.rejects(gate.run(async () => { throw new Error('provider 500'); }), /provider 500/);
  assert.equal(await gate.run(async () => 'next'), 'next');
  assert.equal(gate.stats().in_flight, 0);
});
