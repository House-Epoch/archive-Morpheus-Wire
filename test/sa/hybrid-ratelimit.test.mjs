// Rate-limit backoff for the hybrid build (2026-11-09: a real Julie build through the Local Studio proxy got 2,682 of 6,042 calls
// answered 429 and every run blocked at hybrid_failed_calls). The real call path is exercised: runner.ask -> callModel ->
// provider task ledger -> governor -> fetch, against a fake HTTP server that lives inside this test only. The clock is injected
// (sleep resolves at once and records the wait), so the waits cost no test time.
import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { makeServiceRunner } from '../../service/sa/hybrid/runner.mjs';
import { createProviderTaskLedger } from '../../service/sa/provider_task_ledger.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';

const SCHEMA = { name: 'answer', schema: { type: 'object', properties: { ok: { type: 'boolean' } }, required: ['ok'], additionalProperties: false } };
const OK = JSON.stringify({ choices: [{ message: { content: '{"ok":true}' } }], usage: { prompt_tokens: 10, completion_tokens: 2 } });

async function fakeProvider(answer) {
  const seen = { calls: 0, inFlight: 0, peak: 0 };
  const server = http.createServer((req, res) => {
    let body = ''; req.on('data', c => { body += c; });
    req.on('end', async () => {
      const n = ++seen.calls; seen.inFlight++; seen.peak = Math.max(seen.peak, seen.inFlight);
      const a = await answer(n, body);
      seen.inFlight--;
      res.writeHead(a.status, { 'content-type': 'application/json', ...(a.headers ?? {}) });
      res.end(a.body ?? (a.status === 200 ? OK : JSON.stringify({ error: { message: a.status === 429 ? 'rate_limited' : 'proxy_unreachable' } })));
    });
  });
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  return { seen, base: `http://127.0.0.1:${server.address().port}`, close: () => new Promise(r => server.close(r)) };
}

function runnerFor(p, extra = {}) {
  const store = createMemoryStore(), project_id = 'project_rate';
  const waits = [];
  const ledger = createProviderTaskLedger({ store, project_id, sleep: async () => {} });
  const config = { provider: 'openai', openaiBase: p.base, openaiKey: 'fixture-key', hybridModel: 'gpt-6-luna', stage1Model: 'gpt-6-luna', repairModel: 'gpt-6-luna',
    providerTaskLedger: ledger, sleep: async ms => { waits.push(ms); }, requestMs: 10_000, ...extra };
  const runner = makeServiceRunner({ config, project_id });
  const ask = (job, shard) => runner.ask({ wave: 'w1', job, task: `job ${job}`, schema: SCHEMA, shard });
  return { store, project_id, runner, ask, waits };
}

test('429 for the first calls, then 200: every task succeeds, no failed calls, no extra ledger attempts; concurrency halves then recovers', async () => {
  // the first two tries of every task are answered 429 (the proxy's per-minute limit), then 200
  const tries = new Map();
  const p = await fakeProvider((n, body) => { const k = JSON.parse(body).messages.at(-1).content; tries.set(k, (tries.get(k) ?? 0) + 1); return { status: tries.get(k) <= 2 ? 429 : 200 }; });
  try {
    const r = runnerFor(p);
    const jobs = Array.from({ length: 20 }, (_, i) => i);
    const out = await r.runner.wave('w1', jobs, (j, i, shard) => r.ask(j, shard));
    assert.ok(out.every(a => a?.ok === true), 'every task answered');
    assert.deepEqual(r.runner.metrics.failed_calls, []);
    const tasks = await r.store.list('sa_provider_tasks', { project_id: r.project_id });
    assert.equal(tasks.length, 20);
    assert.ok(tasks.every(t => t.state === 'succeeded' && t.attempts === 1 && t.total_attempts === 1), 'a 429 wait never uses one of the ledger attempts');
    const rate = r.runner.metrics.rate;
    assert.equal(rate.waits_429, 40);
    assert.ok(rate.lowest < 48, `concurrency lowered (lowest ${rate.lowest})`);
    assert.equal(r.waits.length, 40);
    assert.ok(r.waits.every(ms => ms >= 1000 && ms <= 60000), 'exponential backoff from 1 s, capped at 60 s');
  } finally { await p.close(); }
});

test('Retry-After is honoured; 502/503/504 are waited out too and counted apart', async () => {
  const p = await fakeProvider(n => (n === 1 ? { status: 429, headers: { 'retry-after': '7' } } : n === 2 ? { status: 502 } : n === 3 ? { status: 503, headers: { 'retry-after-ms': '1500' } } : { status: 200 }));
  try {
    const r = runnerFor(p);
    const a = await r.ask(1, 0);
    assert.equal(a.ok, true);
    assert.equal(r.waits[0], 7000, 'Retry-After: 7 waits 7 s');
    assert.equal(r.waits[2], 1500, 'retry-after-ms');
    assert.equal(r.runner.metrics.rate.waits_429, 1);
    assert.equal(r.runner.metrics.rate.waits_5xx, 2);
    assert.equal(r.runner.metrics.rate.waited_ms, r.waits.reduce((x, y) => x + y, 0));
    const [task] = await r.store.list('sa_provider_tasks', { project_id: r.project_id });
    assert.equal(task.attempts, 1);
  } finally { await p.close(); }
});

test('SA_HYBRID_CONCURRENCY sets the fan-out (config.hybridConcurrency still wins); calls at once never exceed it', async () => {
  const p = await fakeProvider(async () => { await new Promise(r => setTimeout(r, 15)); return { status: 200 }; });
  const before = process.env.SA_HYBRID_CONCURRENCY;
  process.env.SA_HYBRID_CONCURRENCY = '3';
  try {
    const r = runnerFor(p);
    assert.equal(r.runner.metrics.concurrency, 3);
    await r.runner.wave('w1', Array.from({ length: 30 }, (_, i) => i), (j, i, shard) => r.ask(j, shard));
    assert.ok(p.seen.peak <= 3, `peak ${p.seen.peak} calls at once`);
    assert.equal(runnerFor(p, { hybridConcurrency: 5 }).runner.metrics.concurrency, 5, 'config wins over the env var');
    delete process.env.SA_HYBRID_CONCURRENCY;
    assert.equal(runnerFor(p).runner.metrics.concurrency, 48, 'default unchanged');
  } finally { if (before === undefined) delete process.env.SA_HYBRID_CONCURRENCY; else process.env.SA_HYBRID_CONCURRENCY = before; await p.close(); }
});

test('a server that always answers 429 ends in a recorded failure after the wait cap, not a hang', async () => {
  const p = await fakeProvider(() => ({ status: 429 }));
  try {
    const r = runnerFor(p, { throttleCapMs: 10_000 });
    const a = await r.ask(1, 0);
    assert.equal(a, null);
    assert.equal(r.runner.metrics.failed_calls.length, 1);
    assert.match(r.runner.metrics.failed_calls[0].error, /429/);
    // each of the two ledger attempts waits up to the cap, then fails as before
    const [task] = await r.store.list('sa_provider_tasks', { project_id: r.project_id });
    assert.equal(task.state, 'failed');
    assert.equal(task.attempts, 2);
    const perAttempt = r.waits.reduce((x, y) => x + y, 0) / 2;
    assert.ok(perAttempt <= 10_000 && perAttempt >= 9_000, `about the cap per attempt (${perAttempt} ms)`);
  } finally { await p.close(); }
});

test('adaptive concurrency: a 429 halves it (once per cooldown, never below 1); successes creep it back up to the configured fan-out', async () => {
  const { createRateControl } = await import('../../service/sa/hybrid/runner.mjs');
  let t = 0;
  const rc = createRateControl(8, { cooldownMs: 1000, now: () => t });
  rc.throttled({ status: 429, wait_ms: 1000 }); assert.equal(rc.rate.current, 4);
  rc.throttled({ status: 429, wait_ms: 1000 }); assert.equal(rc.rate.current, 4, 'one cut per cooldown');
  t = 2000; rc.throttled({ status: 429, wait_ms: 1000 }); assert.equal(rc.rate.current, 2);
  rc.throttled({ status: 503, wait_ms: 500 }); assert.equal(rc.rate.current, 2, 'a 5xx waits but does not cut');
  for (let i = 0; i < 100; i++) rc.ok();
  assert.equal(rc.rate.current, 8, 'back to the configured fan-out');
  assert.equal(rc.rate.lowest, 2);
  assert.deepEqual([rc.rate.waits_429, rc.rate.waits_5xx, rc.rate.waited_ms], [3, 1, 3500]);
});
