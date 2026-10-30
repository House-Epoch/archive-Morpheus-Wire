import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createProviderTaskLedger } from '../../service/sa/provider_task_ledger.mjs';

const project_id = 'project_retry_ledger';
const key = n => String(n).padStart(64, '0');
const transient = () => Object.assign(new Error('network reset'), { transport: true });

test('provider task ledger bounds a transient model task to two calls and reuses success after restart', async () => {
  const store = createMemoryStore();
  let calls = 0;
  const first = createProviderTaskLedger({ store, project_id });
  const result = await first.runTask(key(1), key(11), async () => {
    calls++;
    if (calls === 1) throw transient();
    return { text: 'cached model result' };
  });
  assert.deepEqual(result, { text: 'cached model result' });
  assert.equal(calls, 2);

  const restarted = createProviderTaskLedger({ store, project_id });
  const reused = await restarted.runTask(key(1), key(11), async () => { calls++; return { text: 'unexpected duplicate' }; });
  assert.deepEqual(reused, result);
  assert.equal(calls, 2);
});

test('successful siblings remain cached while one exhausted task gets only an explicit new generation', async () => {
  const store = createMemoryStore();
  const ledger = createProviderTaskLedger({ store, project_id });
  await ledger.runTask(key(2), key(12), async () => ({ text: 'sibling' }));
  let failedCalls = 0;
  await assert.rejects(ledger.runTask(key(3), key(13), async () => { failedCalls++; throw transient(); }), /network reset/);
  assert.equal(failedCalls, 2);

  const nextRun = createProviderTaskLedger({ store, project_id });
  assert.deepEqual(await nextRun.runTask(key(2), key(12), async () => { failedCalls++; }), { text: 'sibling' });
  await assert.rejects(nextRun.runTask(key(3), key(13), async () => { failedCalls++; }), /TASK_RETRY_REQUIRED/);
  assert.equal(failedCalls, 2);

  const manual = createProviderTaskLedger({ store, project_id, retryTaskKey: key(3) });
  assert.deepEqual(await manual.runTask(key(3), key(13), async () => { failedCalls++; return { text: 'manual result' }; }), { text: 'manual result' });
  assert.equal(failedCalls, 3);
  assert.equal((await store.get('sa_provider_tasks', { project_id, task_key: key(3) })).generation, 1);
});

test('a persisted in-flight call is ambiguous after restart and is never automatically resubmitted', async () => {
  const store = createMemoryStore();
  await store.insert('sa_provider_tasks', { project_id, task_key: key(4), request_hash: key(14), generation: 0,
    attempts: 1, total_attempts: 1, state: 'in_flight', result: null, error: null });
  const restarted = createProviderTaskLedger({ store, project_id });
  let calls = 0;
  await assert.rejects(restarted.runTask(key(4), key(14), async () => { calls++; }), /TASK_AMBIGUOUS/);
  assert.equal(calls, 0);
  assert.equal((await restarted.failures())[0].state, 'in_flight');
});

test('recovery-only ledger reuses succeeded receipts and refuses every cache miss without invoking the provider', async () => {
  const store = createMemoryStore();
  const initial = createProviderTaskLedger({ store, project_id });
  await initial.runTask(key(6), key(16), async () => ({ text: 'saved result' }));
  let calls = 0;
  const recovery = createProviderTaskLedger({ store, project_id, recoveryOnly: true });
  assert.deepEqual(await recovery.runTask(key(6), key(16), async () => { calls++; return { text: 'unexpected' }; }), { text: 'saved result' });
  await assert.rejects(recovery.runTask(key(7), key(17), async () => { calls++; return { text: 'unexpected' }; }), /TASK_RECOVERY_CACHE_MISS/);
  assert.equal(calls, 0);
  assert.equal(await store.get('sa_provider_tasks', { project_id, task_key: key(7) }), null, 'a miss creates no provider-task claim');
  assert.deepEqual((await recovery.failures()).map(row => [row.task_key, row.state, row.error]), [[key(7), 'missing', 'TASK_RECOVERY_CACHE_MISS']]);
});

test('concurrent ledger instances can claim one provider task only once', async () => {
  const store = createMemoryStore();
  const a = createProviderTaskLedger({ store, project_id });
  const b = createProviderTaskLedger({ store, project_id });
  let calls = 0, release;
  const gate = new Promise(resolve => { release = resolve; });
  const first = a.runTask(key(5), key(15), async () => { calls++; await gate; return { text: 'one' }; });
  await new Promise(resolve => setImmediate(resolve));
  await assert.rejects(b.runTask(key(5), key(15), async () => { calls++; return { text: 'two' }; }), /TASK_AMBIGUOUS/);
  release();
  assert.deepEqual(await first, { text: 'one' });
  assert.equal(calls, 1);
});
