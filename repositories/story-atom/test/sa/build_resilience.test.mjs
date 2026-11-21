// Builds that can never start stop with a reason, a dead run is never handed out as the run going, and a build cut off by a
// restart is picked up from its receipts (2026-10-30: a deploy cut Orchid's build; the retry then polled 0 time points forever).
// Phase 3 (Morpheus Wire Simplification Plan): the hybrid build is the only engine, so the fixtures drive it — the
// fixture model for builds that succeed, a governor BuildAbort for the provider that refuses sign-in.
import test from 'node:test';
import assert from 'node:assert/strict';
import { callTool } from '../../service/sa/tools.mjs';
import { settled, readRun } from '../../service/sa/runs.mjs';
import { createProviderTaskLedger } from '../../service/sa/provider_task_ledger.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser } from '../../service/sa/projects.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';
import { fakeModel, SCRIPT } from '../helpers/hybrid_fake.mjs';
import { BuildAbort } from '../../service/sa/hybrid/model-governor.mjs';

const fixture = (callModel, extra = {}) => ({ build: 'hybrid', provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0,
  waitPollMs: 1, waitBlockedMs: 20, callModel, ...extra });
const answer = fakeModel([]);
// A project whose source is really ingested, so the hybrid build has its input.
async function sourcedProject(callModel, extra = {}) {
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'EJ' });
  const ctx = { store, deps: { pregraphConfig: fixture(callModel, extra) } };
  const start = await callTool(ctx, user.id, 'story_atom_start', { name: 'Resilience', text: SCRIPT.slice(0, 4200) });
  await settled(start.run);
  return { store, user, ctx, project_id: start.project_id };
}
// A row left 'running' by a process that is gone: nothing in this process runs it.
const deadRun = (store, project_id, kind) => store.insert('sa_runs', { id: 'run_dead' + kind.length + Math.random().toString(16).slice(2, 8), project_id, kind,
  status: 'running', job: 3, jobs: null, result: null, error: null, finished_at: null });

test('a build on a project with no source stops with HYBRID_SOURCE_MISSING instead of waiting forever', async () => {
  const { store, user, project_id } = await projectWithTimePoints(0);
  const ctx = { store, deps: { pregraphConfig: fixture(answer) } };
  const started = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  await settled(started.run);
  const run = await callTool(ctx, user.id, 'story_atom_run', { run: started.run });
  assert.deepEqual([run.status, run.error], ['failed', 'HYBRID_SOURCE_MISSING']);
  assert.equal(run.graph_status, 'failed');
});

test('a build whose ingest failed stops with PREGRAPH_INGEST_FAILED', async () => {
  const { store, user, project_id } = await projectWithTimePoints(0);
  await store.insert('sa_runs', { id: 'run_ingestfailed01', project_id, kind: 'ingest_source', status: 'failed', job: 0, jobs: 2, result: null,
    error: 'PDF_PARSE_FAILED', finished_at: new Date().toISOString() });
  const ctx = { store, deps: { pregraphConfig: fixture(answer) } };
  const started = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  await settled(started.run);
  assert.equal((await readRun(store, started.run)).error, 'PREGRAPH_INGEST_FAILED');
});

test('a build still waiting on a live ingest past waitMaxMs stops with PREGRAPH_WAIT_TIMEOUT', async () => {
  const { store, user, project_id } = await projectWithTimePoints(0);
  const { startBackgroundRun } = await import('../../service/sa/runs.mjs');
  let release;
  const ingest = await startBackgroundRun(store, { project_id, kind: 'ingest_source', work: () => new Promise(r => { release = r; }) });
  const ctx = { store, deps: { pregraphConfig: fixture(answer, { waitMaxMs: 30 }) } };
  const started = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  await settled(started.run);
  assert.equal((await readRun(store, started.run)).error, 'PREGRAPH_WAIT_TIMEOUT');
  release(); await settled(ingest.run);
});

test('story_atom_next does not answer "running" for a run no process is running: it is marked interrupted', async () => {
  const { store, user, project_id } = await projectWithTimePoints(2);
  const dead = await deadRun(store, project_id, 'ingest_source');
  const next = await callTool({ store }, user.id, 'story_atom_next', { project_id });
  assert.notEqual(next.status, 'running');
  assert.deepEqual([(await readRun(store, dead.id)).status, (await readRun(store, dead.id)).error], ['failed', 'RUN_INTERRUPTED']);
});

test('a new build start is never handed a dead run as the build already running', async () => {
  const { store, user, ctx, project_id } = await sourcedProject(answer);
  const dead = await deadRun(store, project_id, 'pregraph_build');
  const started = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  assert.notEqual(started.run, dead.id);
  assert.equal(started.already_running, undefined);
  assert.equal((await readRun(store, dead.id)).error, 'RUN_INTERRUPTED');
  await settled(started.run);
  const run = await callTool(ctx, user.id, 'story_atom_run', { run: started.run });
  assert.equal(run.graph_status, 'satisfied');
  assert.equal(run.result.resumed_from, dead.id, 'the new run picks up the interrupted build');
});

test('a build picked up after an interruption makes each call cut off in flight once more and reuses every receipt', async () => {
  // Build A: the provider refuses the sign-in, so the governor stops the build at once with its one call's ledger row written.
  const refused = async () => { throw new BuildAbort('auth_failed', 'provider answered 401'); };
  const { store, user, ctx, project_id } = await sourcedProject(refused);
  const a = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  await settled(a.run);
  const aRows = await store.list('sa_provider_tasks', { project_id });
  assert.equal(aRows.length, 1, 'build A claimed exactly one provider task before the governor stopped it');
  const [row] = aRows;
  // What a restart leaves behind: the call still in flight, the run interrupted.
  await store.update('sa_provider_tasks', { project_id, task_key: row.task_key }, { state: 'in_flight', attempts: 1, error: null });
  await store.update('sa_runs', { id: a.run }, { status: 'failed', error: 'RUN_INTERRUPTED' });

  let calls = 0;
  const base = fakeModel([]);
  const counting = async args => { calls++; return base(args); };
  const ctxB = { store, deps: { pregraphConfig: fixture(counting) } };
  const b = await callTool(ctxB, user.id, 'story_atom_pregraph_start', { project_id });
  await settled(b.run);
  const run = await callTool(ctxB, user.id, 'story_atom_run', { run: b.run });
  assert.equal(run.graph_status, 'satisfied', JSON.stringify(run.result?.provider_task_failures ?? run.error));
  assert.equal(run.result.resumed_from, a.run);
  assert.equal(run.result.reclaimed_in_flight, 1);
  const after = await store.get('sa_provider_tasks', { project_id, task_key: row.task_key });
  assert.deepEqual([after.state, after.attempts], ['succeeded', 2], 'the lost call is made once more');
  const rows = await store.list('sa_provider_tasks', { project_id });
  assert.equal(calls, rows.length, 'build B pays each task once; every other answer of A was never paid for');
  assert.ok(rows.filter(r => r.task_key !== row.task_key).every(r => r.attempts === 1));
});

test('reclaimInFlight takes over a foreign in-flight claim once, within the two-attempt cap, never its own', async () => {
  const store = createMemoryStore(), project_id = 'project_reclaim', key = n => String(n).padStart(64, '0');
  await store.insert('sa_provider_tasks', { project_id, task_key: key(1), request_hash: key(11), generation: 0,
    attempts: 1, total_attempts: 1, state: 'in_flight', result: null, error: null });
  await store.insert('sa_provider_tasks', { project_id, task_key: key(2), request_hash: key(12), generation: 0,
    attempts: 2, total_attempts: 2, state: 'in_flight', result: null, error: null });
  const ledger = createProviderTaskLedger({ store, project_id, reclaimInFlight: true });
  assert.deepEqual(await ledger.runTask(key(1), key(11), async () => ({ text: 'again' })), { text: 'again' });
  await assert.rejects(ledger.runTask(key(2), key(12), async () => ({ text: 'third' })), /TASK_RETRY_REQUIRED/);
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const first = ledger.runTask(key(3), key(13), async () => { await gate; return { text: 'one' }; });
  await new Promise(resolve => setImmediate(resolve));
  await assert.rejects(ledger.runTask(key(3), key(13), async () => ({ text: 'two' })), /TASK_AMBIGUOUS/);
  release(); await first;
  assert.equal(ledger.reclaimed(), 1);
});
