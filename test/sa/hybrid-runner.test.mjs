import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createProviderTaskLedger } from '../../service/sa/provider_task_ledger.mjs';
import { makeServiceRunner } from '../../service/sa/hybrid/runner.mjs';

const schema = { name: 'thing', schema: { type: 'object', properties: { a: { type: 'string' } }, required: ['a'], additionalProperties: false } };
const reply = (o, usage = {}) => ({ text: JSON.stringify(o), input: 1000, output: 100, cached: 800, ...usage });
const transport = msg => Object.assign(new Error(msg), { transport: true });

test('ask sends front+snapshot as system, the task as the prompt, a strict schema, the hybrid cache key and the 180 s timeout', async () => {
  const seen = [];
  const config = { callModel: async args => { seen.push(args); return reply({ a: 'x' }); } };
  const R = makeServiceRunner({ config, project_id: 'p1', generation: 2, front: 'FRONT' });
  const out = await R.ask({ wave: 'w3_entity', job: 'P01', snapshot: 'SNAP', task: 'TASK t', schema, shard: 0 });
  assert.deepEqual(out, { a: 'x' });
  const [c] = seen;
  assert.equal(c.callType, 'hybrid_w3_entity');
  assert.equal(c.model, 'gpt-6-luna');
  assert.equal(c.effort, 'low');
  assert.equal(c.system, 'FRONT\n\nSNAP');
  assert.equal(c.prompt, 'TASK t');
  assert.deepEqual(c.responseFormat, { type: 'json_schema', json_schema: { name: 'thing', strict: true, schema: schema.schema } });
  assert.equal(c.cacheKey, 'hy-p1-g2-w3_entity-0');
  assert.equal(c.config.requestMs, 180000);
  // no snapshot: the system message is the front alone; effort and cacheWave overrides are honoured
  await R.ask({ wave: 'w1_time_graph', cacheWave: 'w1', job: 'j', task: 't', schema, effort: 'medium' });
  assert.equal(seen[1].system, 'FRONT');
  assert.equal(seen[1].effort, 'medium');
  assert.equal(seen[1].cacheKey, 'hy-p1-g2-w1-0');
});

test('an unparsed answer is null, logged, counted failed and never asked again', async () => {
  let calls = 0;
  const config = { callModel: async () => { calls++; return { text: 'not json', input: 10, output: 1 }; } };
  const R = makeServiceRunner({ config, project_id: 'p1' });
  assert.equal(await R.ask({ wave: 'w2', job: 'j', task: 't', schema }), null);
  assert.equal(calls, 1);
  assert.equal(R.metrics.waves.w2.failed, 1);
  assert.equal(R.metrics.failed_calls[0].error, 'unparsed answer');
});

test('a timeout or transport failure returns null and counts failed; the ledger retries it once', async () => {
  const store = createMemoryStore();
  let calls = 0;
  const config = { providerTaskLedger: createProviderTaskLedger({ store, project_id: 'p1' }),
    callModel: async () => { calls++; throw transport('The operation was aborted due to timeout'); } };
  const R = makeServiceRunner({ config, project_id: 'p1' });
  assert.equal(await R.ask({ wave: 'w2', job: 'j', task: 't', schema }), null);
  assert.equal(calls, 2, 'one ledger retry, then the failure is final');
  assert.equal(R.metrics.waves.w2.failed, 1);
  assert.equal(R.metrics.waves.w2.ok, 0);
  assert.match(R.metrics.failed_calls[0].error, /timeout/);
});

test('a build abort (401/403) stops the build instead of becoming a null answer', async () => {
  const config = { callModel: async () => { throw Object.assign(new Error('401'), { buildAbort: true }); } };
  const R = makeServiceRunner({ config, project_id: 'p1' });
  await assert.rejects(R.ask({ wave: 'w2', job: 'j', task: 't', schema }), /401/);
});

test('the ledger reads a repeated call from its receipt: no new call, no new cost; a new generation pays again', async () => {
  const store = createMemoryStore();
  let calls = 0;
  const mk = generation => makeServiceRunner({ project_id: 'p1', generation, front: 'F',
    config: { providerTaskLedger: createProviderTaskLedger({ store, project_id: 'p1' }), callModel: async () => { calls++; return reply({ a: 'x' }); } } });
  const first = mk(0);
  assert.deepEqual(await first.ask({ wave: 'w3_prop', job: 'j', task: 't', schema }), { a: 'x' });
  assert.equal(calls, 1);
  assert.ok(first.spent() > 0);
  const again = mk(0);
  assert.deepEqual(await again.ask({ wave: 'w3_prop', job: 'j', task: 't', schema }), { a: 'x' });
  assert.equal(calls, 1, 'receipt replay, nothing paid');
  assert.equal(again.spent(), 0);
  assert.equal(again.metrics.waves.w3_prop.replayed, 1);
  assert.equal(again.metrics.waves.w3_prop.ok, 1);
  const next = mk(1);
  await next.ask({ wave: 'w3_prop', job: 'j', task: 't', schema });
  assert.equal(calls, 2, 'generation + 1 is a new cache key and a new call');
});

test('cost uses the frozen price and wave() warms each shard, bounds in-flight and reports progress', async () => {
  let live = 0, peak = 0;
  const config = { callModel: async () => { live++; peak = Math.max(peak, live); await new Promise(r => setTimeout(r, 5)); live--; return reply({ a: 'x' }, { input: 1_000_000, cached: 500_000, output: 1_000_000 }); } };
  const progress = [];
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'hy-runner-'));
  const R = makeServiceRunner({ config: { ...config, hybridConcurrency: 4 }, project_id: 'p1', progress: w => progress.push(w), outDir: dir });
  const res = await R.wave('w5', Array.from({ length: 12 }, (_, i) => i), (j, i, sh) => R.ask({ wave: 'w5', job: String(j), task: 't' + j, schema, shard: sh }), { shards: 2 });
  assert.equal(res.length, 12);
  assert.ok(peak <= 4, 'in-flight bound, got ' + peak);
  assert.deepEqual(progress, ['w5']);
  // 0.5M uncached * 0.10 + 0.5M cached * 0.01 + 1M out * 0.50 = 0.05 + 0.005 + 0.5 per call
  assert.ok(Math.abs(R.spent() - 12 * 0.555) < 1e-9);
  assert.equal(R.metrics.waves.w5.calls, 12);
  const lines = fs.readFileSync(path.join(dir, 'calls.jsonl'), 'utf8').trim().split('\n').map(JSON.parse);
  assert.equal(lines.length, 12);
  assert.equal(lines[0].wave, 'w5');
  const answers = fs.readFileSync(path.join(dir, 'answers.jsonl'), 'utf8').trim().split('\n').map(JSON.parse);
  assert.equal(answers.length, 12);
  assert.ok(answers.every(a => a.wave === 'w5' && a.answer && typeof a.answer === 'object'));
  const metrics = JSON.parse(fs.readFileSync(path.join(dir, 'metrics.json'), 'utf8'));
  assert.equal(metrics.total.calls, 12);
  fs.rmSync(dir, { recursive: true, force: true });
});
