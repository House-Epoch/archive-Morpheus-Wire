// A long script's build must get past Binding (EJ 2026-11-05, 1,055 time points): Binding failed three times. One wave
// of a thousand calls timed out on a clock that also counted the wait for a slot and for rate limits; a call the provider
// never answered held the build until a deploy cut it off; and every call that had failed twice could only be retried one
// task key at a time. A start or a retry now gives every failed call a new try in one run.
import test from 'node:test';
import assert from 'node:assert/strict';
import { callTool } from '../../service/sa/tools.mjs';
import { settled } from '../../service/sa/runs.mjs';
import { createProviderTaskLedger } from '../../service/sa/provider_task_ledger.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { callModel } from '../../pregraph/pregraph.mjs';
import { runPresenceWave } from '../../pregraph/skill/binding.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const key = n => String(n).padStart(64, '0');
const transient = () => Object.assign(new Error('network reset'), { transport: true });
const fixture = (callModel, extra = {}) => ({ build: 'legacy', provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0,
  waitPollMs: 1, waitBlockedMs: 20, callModel, ...extra });
const answer = async () => ({ text: '{"action":"A person waits."}', input: 1, output: 1 });

test('a request the provider never answers is cut once it has its slot and comes back as a network failure, never a hung build', { timeout: 5000 }, async () => {
  let sent = 0;
  const fetch = (url, init) => { sent++; return new Promise((_, no) => init.signal.addEventListener('abort', () => no(init.signal.reason))); };
  // The timeout's timer is unref'd and a fake fetch holds no socket: keep the process open while it runs (the Linux build cancelled the file).
  const hold = setInterval(() => {}, 1000);
  const err = await callModel({ model: 'gpt-6-luna', prompt: 'x', config: { provider: 'openai', openaiKey: 'k', openaiBase: 'https://api.test/v1', fetch, retryJitterMs: 0, requestMs: 20 } })
    .then(() => null, e => e).finally(() => clearInterval(hold));
  assert.ok(err, 'the call ends');
  assert.equal(err.transport, true, 'a timeout is retried like a dropped connection: ' + err?.message);
  assert.ok(sent >= 1);
});

test('a presence call is not cut by a clock of its own: waiting for a slot or a rate limit is not a hang', async () => {
  const nodes = [{ id: 'l1', kind: 'locations', name: 'Hall' }];
  const g = { nodes: new Map(nodes.map(n => [n.id, n])), semantic: [], parents: {}, tps: [{ id: 'a', text: 'A' }], byKind: k => nodes.filter(n => n.kind === k) };
  const ask = ({ signal }) => new Promise((r, no) => {
    const t = setTimeout(() => r({ text: JSON.stringify({ location: 'l1', present: [], done: '' }), input: 1, output: 1 }), 40);
    signal?.addEventListener('abort', () => { clearTimeout(t); no(signal.reason); });
  });
  const out = await runPresenceWave({ config: { microCallMs: 5 }, ask, record: async () => {}, project: 'x' }, g);
  assert.deepEqual(out.entries, [{ time_point: 'a', location: 'l1', cast: [] }]);
});

test('retryFailed: every call that failed twice before, and every call left in flight, gets one new generation; receipts are reused', async () => {
  const store = createMemoryStore(), project_id = 'project_retry_all';
  const row = (n, state, attempts) => store.insert('sa_provider_tasks', { project_id, task_key: key(n), request_hash: key(n + 10), generation: 0,
    attempts, total_attempts: attempts, state, result: state === 'succeeded' ? { text: 'saved' } : null, error: state === 'failed' ? 'micro call timed out' : null });
  await row(1, 'failed', 2); await row(2, 'failed', 2); await row(3, 'in_flight', 1); await row(4, 'succeeded', 1);
  const ledger = createProviderTaskLedger({ store, project_id, retryFailed: true });
  let calls = 0;
  const call = async () => { calls++; return { text: 'new' }; };
  for (const n of [1, 2, 3]) assert.deepEqual(await ledger.runTask(key(n), key(n + 10), call), { text: 'new' });
  assert.deepEqual(await ledger.runTask(key(4), key(14), call), { text: 'saved' });
  assert.equal(calls, 3, 'only the failed and stranded calls are made again');
  for (const n of [1, 2, 3]) assert.deepEqual(Object.values((({ state, generation, attempts }) => ({ state, generation, attempts }))(await store.get('sa_provider_tasks', { project_id, task_key: key(n) }))), ['succeeded', 1, 1]);
  assert.deepEqual(await ledger.failures(), []);
});

test('retryFailed: inside its own run a call still gets only two tries, and a claim of its own is never taken over', async () => {
  const store = createMemoryStore(), project_id = 'project_retry_own';
  const ledger = createProviderTaskLedger({ store, project_id, retryFailed: true });
  let calls = 0;
  await assert.rejects(ledger.runTask(key(5), key(15), async () => { calls++; throw transient(); }), /network reset/);
  await assert.rejects(ledger.runTask(key(5), key(15), async () => { calls++; throw transient(); }), /TASK_RETRY_REQUIRED/);
  assert.equal(calls, 2);
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const first = ledger.runTask(key(6), key(16), async () => { await gate; return { text: 'one' }; });
  await new Promise(resolve => setImmediate(resolve));
  await assert.rejects(ledger.runTask(key(6), key(16), async () => ({ text: 'two' })), /TASK_AMBIGUOUS/);
  release();
  assert.deepEqual(await first, { text: 'one' });
});

// A build whose first call fails twice ends blocked; the person (or their agent) starts again
async function blockedBuild() {
  const { store, user, project_id } = await projectWithTimePoints(1);
  let failing = true;
  const flaky = async () => { if (failing) throw transient(); return answer(); };
  const ctx = { store, deps: { pregraphConfig: fixture((...a) => flaky(...a)) } };
  const a = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  await settled(a.run);
  const blocked = await callTool(ctx, user.id, 'story_atom_run', { run: a.run });
  assert.equal(blocked.graph_status, 'blocked');
  assert.ok(blocked.result.provider_task_failures.length);
  failing = false;
  return { ctx, user, project_id, store, a };
}

test('a start after a blocked build gives every failed call a new try and the build finishes', async () => {
  const { ctx, user, project_id, a } = await blockedBuild();
  const b = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  await settled(b.run);
  const run = await callTool(ctx, user.id, 'story_atom_run', { run: b.run });
  assert.equal(run.graph_status, 'satisfied', JSON.stringify(run.result?.provider_task_failures ?? run.error));
  assert.equal(run.result.retried_from, a.run);
});

test('story_atom_pregraph_retry with no task_key retries every failed call of the project in one run', async () => {
  const { ctx, user, project_id } = await blockedBuild();
  const b = await callTool(ctx, user.id, 'story_atom_pregraph_retry', { project_id });
  await settled(b.run);
  const run = await callTool(ctx, user.id, 'story_atom_run', { run: b.run });
  assert.equal(run.graph_status, 'satisfied', JSON.stringify(run.result?.provider_task_failures ?? run.error));
});

test('a resume after an interruption reclaims a call cut off with a try left, and starts over every call that had used both', async () => {
  const store = createMemoryStore(), project_id = 'project_resume_all';
  const row = (n, state, attempts) => store.insert('sa_provider_tasks', { project_id, task_key: key(n), request_hash: key(n + 10), generation: 0,
    attempts, total_attempts: attempts, state, result: null, error: null });
  await row(1, 'in_flight', 1); await row(2, 'in_flight', 2); await row(3, 'failed', 2);
  const ledger = createProviderTaskLedger({ store, project_id, retryFailed: true, reclaimInFlight: true });
  for (const n of [1, 2, 3]) assert.deepEqual(await ledger.runTask(key(n), key(n + 10), async () => ({ text: 'ok' })), { text: 'ok' });
  const got = async n => { const r = await store.get('sa_provider_tasks', { project_id, task_key: key(n) }); return [r.state, r.generation, r.attempts]; };
  assert.deepEqual([await got(1), await got(2), await got(3)], [['succeeded', 0, 2], ['succeeded', 1, 1], ['succeeded', 1, 1]]);
  assert.equal(ledger.reclaimed(), 2);
});
