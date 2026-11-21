import test from 'node:test';
import assert from 'node:assert/strict';
import { callTool, TOOLS } from '../../service/sa/tools.mjs';
import { settled } from '../../service/sa/runs.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser } from '../../service/sa/projects.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';
import { fakeModel, SCRIPT } from '../helpers/hybrid_fake.mjs';
import { HYBRID_STEPS } from '../../service/sa/hybrid/build.mjs';
import { ENGINE_STEPS } from '../../service/sa/runs.mjs';

// Phase 3 (Morpheus Wire Simplification Plan): the hybrid build is the only graph engine, so these run/recovery
// contracts are exercised through the real hybrid chain with the fixture model (test/helpers/hybrid_fake.mjs).
const hybridConfig = log => ({ build: 'hybrid', provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0, waitPollMs: 5, callModel: fakeModel(log) });
const TEXT = SCRIPT.slice(0, 4200);

async function builtProject(log, name) {
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'EJ' });
  const ctx = { store, deps: { pregraphConfig: hybridConfig(log) } };
  const start = await callTool(ctx, user.id, 'story_atom_start', { name, text: TEXT });
  await settled(start.run);
  return { store, user, ctx, project_id: start.project_id };
}

test('Story Atom exposes an owner-scoped durable pregraph run and truthful canonical status', async () => {
  const log = [];
  const { store, user, ctx, project_id } = await builtProject(log, 'Durable');
  assert.ok(TOOLS.some(tool => tool.name === 'story_atom_pregraph_start'));

  await assert.rejects(callTool(ctx, 'user_other', 'story_atom_pregraph_start', { project_id }), /NO_SUCH_PROJECT/);
  assert.equal((await store.list('sa_runs', { project_id })).filter(r => r.kind === 'pregraph_build').length, 0, 'unauthorized start creates no run row');

  const started = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  assert.equal(started.status, 'running');
  assert.equal(started.project_id, project_id);
  const initial = await callTool(ctx, user.id, 'story_atom_run', { run: started.run });
  assert.equal(initial.kind, 'pregraph_build');
  assert.equal(initial.completion_scope, 'graph_workflow');
  await settled(started.run);

  const final = await callTool(ctx, user.id, 'story_atom_run', { run: started.run });
  assert.equal(final.done, true);
  assert.equal(final.status, 'done');
  assert.equal(final.result.completion_scope, 'graph_workflow');
  assert.equal(final.graph_status, 'satisfied', 'graph success comes from Story Atom canonical readback');
  assert.equal(final.workflow_graph_status, 'satisfied');
  assert.equal(final.graph_readback.status, 'saved');
  assert.ok(final.graph_readback.counts.nodes > 0);
  await assert.rejects(callTool(ctx, 'user_other', 'story_atom_graph_readback', { project_id }), /NO_SUCH_PROJECT/);
  await assert.rejects(callTool(ctx, 'user_other', 'story_atom_run', { run: started.run }), /NO_SUCH_RUN/);
});

test('a satisfied workflow with no durable story nodes reports an empty graph', async () => {
  const { store, user, project_id } = await projectWithTimePoints(0);
  const { addSource, segmentSource } = await import('../../service/sa/sources.mjs');
  const source = await addSource(store, { project_id, text: 'A person waits by the door.', created_by: user.id });
  await segmentSource(store, project_id, source.id);
  const tpCount = (await store.list('sa_time_points', { project_id })).length;
  assert.ok(tpCount >= 1);
  // The hybrid chain with a writer that writes nothing: the workflow completes while the canonical readback
  // stays empty — a finished workflow never proves story rows were saved.
  const hybridDeps = {
    makeServiceRunner: async () => ({ metrics: { waves: {}, failed_calls: [] }, close: async () => {} }),
    runHybrid: async ({ input }) => ({ time_points: input.points.length, people: [], places: [], nodes: [], kinds: {}, tg: [], wardrobe_states: [] }),
    writeHybridGraph: async () => ({ nodes: 0, edges: 0, versions: 0, by_kind: {} }),
  };
  const config = { build: 'hybrid', provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0, waitPollMs: 5,
    callModel: async () => { throw new Error('the stubbed chain must not call the model'); } };
  const ctx = { store, deps: { pregraphConfig: config, hybridDeps } };
  const started = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  await settled(started.run);
  const final = await callTool(ctx, user.id, 'story_atom_run', { run: started.run });
  assert.equal(final.done, true, 'the workflow finished');
  assert.equal(final.workflow_graph_status, 'satisfied');
  assert.equal(final.graph_status, 'empty', 'a completed workflow does not prove story rows were saved');
  assert.equal(final.graph_readback.status, 'empty');
  assert.equal(final.graph_readback.counts.nodes, 0);
  assert.equal(final.graph_readback.counts.time_points, tpCount);
});

test('graph recovery rebuilds the same project from succeeded task receipts with zero provider calls', async () => {
  const log = [];
  const { store, user, ctx, project_id } = await builtProject(log, 'Recoverable');
  assert.ok(TOOLS.some(tool => tool.name === 'story_atom_pregraph_recover'));
  const initial = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  await settled(initial.run);
  const original = await callTool(ctx, user.id, 'story_atom_run', { run: initial.run });
  assert.equal(original.graph_status, 'satisfied', JSON.stringify(original.error ?? null));
  assert.ok(log.length > 0);
  const savedCalls = log.length;
  const tpCount = (await store.list('sa_time_points', { project_id })).length;

  await store.bulkRemove('sa_edges', await store.list('sa_edges', { project_id }));
  await store.bulkRemove('sa_node_versions', await store.list('sa_node_versions', { project_id }));
  await store.bulkRemove('sa_nodes', await store.list('sa_nodes', { project_id }));
  await store.bulkRemove('sa_time_points', await store.list('sa_time_points', { project_id }));
  await store.bulkRemove('sa_sources', await store.list('sa_sources', { project_id }));
  assert.equal((await callTool(ctx, user.id, 'story_atom_graph_readback', { project_id })).status, 'empty');

  const recovery = await callTool(ctx, user.id, 'story_atom_pregraph_recover', { project_id, source_run_id: 'pg_1234abcd', source_text: TEXT, source_name: 'story.txt' });
  assert.equal(recovery.kind, 'pregraph_recovery');
  await settled(recovery.run);
  const recovered = await callTool(ctx, user.id, 'story_atom_run', { run: recovery.run });
  assert.equal(recovered.status, 'done', JSON.stringify(recovered.error ?? null));
  assert.equal(recovered.graph_status, 'satisfied', JSON.stringify(recovered));
  assert.equal(recovered.result.recovery_of, 'pg_1234abcd');
  assert.ok(recovered.graph_readback.counts.nodes > 0);
  assert.equal((await store.list('sa_sources', { project_id })).length, 1);
  assert.equal((await store.list('sa_time_points', { project_id })).length, tpCount);
  assert.equal(log.length, savedCalls, 'all model results came from the durable task ledger');
  await assert.rejects(callTool(ctx, 'user_other', 'story_atom_pregraph_recover', { project_id, source_run_id: 'pg_1234abcd' }), /NO_SUCH_PROJECT/);
});

test('graph recovery fails its shadow preflight on a missing saved task before touching the project', async () => {
  const log = [];
  const { store, user, ctx, project_id } = await builtProject(log, 'Preflight');
  const initial = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  await settled(initial.run);
  assert.equal((await callTool(ctx, user.id, 'story_atom_run', { run: initial.run })).graph_status, 'satisfied');
  const savedCalls = log.length;
  const tpCount = (await store.list('sa_time_points', { project_id })).length;
  const tasks = await store.list('sa_provider_tasks', { project_id });
  const task = tasks.find(t => t.state === 'succeeded') ?? tasks[0];
  assert.ok(task?.task_key);
  await store.remove('sa_provider_tasks', { project_id, task_key: task.task_key });
  await store.bulkRemove('sa_edges', await store.list('sa_edges', { project_id }));
  await store.bulkRemove('sa_node_versions', await store.list('sa_node_versions', { project_id }));
  await store.bulkRemove('sa_nodes', await store.list('sa_nodes', { project_id }));

  await assert.rejects(callTool(ctx, user.id, 'story_atom_pregraph_recover', { project_id, source_run_id: 'pg_9876abcd' }), /GRAPH_RECOVERY_CACHE_INCOMPLETE/);
  assert.equal((await store.list('sa_nodes', { project_id })).length, 0);
  assert.equal((await store.list('sa_edges', { project_id })).length, 0);
  assert.equal((await store.list('sa_time_points', { project_id })).length, tpCount);
  assert.equal(log.length, savedCalls, 'recovery never submits a missing task to a provider');
});

test('recovery refuses incomplete receipts before changing the owned project', async () => {
  const { store, user, project_id } = await projectWithTimePoints(0);
  let providerCalls = 0;
  const ctx = { store, deps: { pregraphConfig: { provider: 'openai', openaiKey: '',
    callModel: async () => { providerCalls++; throw new Error('provider must not be called'); } } } };
  const source_text = 'A person waits by the door. The rain stops.';
  const args = { project_id, source_run_id: 'pg_01234567', source_text, source_name: 'story.txt' };
  await assert.rejects(callTool(ctx, user.id, 'story_atom_pregraph_recover', args), /GRAPH_RECOVERY_CACHE_INCOMPLETE/);
  const rows = await store.list('sa_sources', { project_id });
  assert.equal(rows.length, 0);
  assert.equal((await store.list('sa_time_points', { project_id })).length, 0);
  assert.equal(providerCalls, 0);
});

test('a fresh project builds end to end from one Story Atom tool call, with no Studio code', async () => {
  const log = [];
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'EJ' });
  const ctx = { store, deps: { pregraphConfig: hybridConfig(log) } };

  // The source is still being cut when the build starts: the build waits on Story Atom's own ingest.
  const start = await callTool(ctx, user.id, 'story_atom_start', { name: 'Fresh build', text: TEXT });
  const build = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id: start.project_id });
  assert.equal(build.status, 'running');
  await settled(start.run);
  await settled(build.run);

  const final = await callTool(ctx, user.id, 'story_atom_run', { run: build.run });
  assert.equal(final.status, 'done', JSON.stringify(final.error ?? null));
  assert.equal(final.graph_status, 'satisfied');
  assert.ok(final.result.time_points >= 1, 'the hybrid build ran over the cut source');
  assert.ok(log.length >= 1, 'the model was called by Story Atom itself');
  const next = await callTool(ctx, user.id, 'story_atom_next', { project_id: start.project_id });
  assert.ok(next.done === true || next.graph_done === true, 'canonical readback reports the graph done');
});

test('a second build start on the same project returns the build already running', async () => {
  const log = [];
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'EJ' });
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const base = fakeModel(log);
  const config = { ...hybridConfig(log), callModel: async args => { await gate; return base(args); } };
  const ctx = { store, deps: { pregraphConfig: config } };
  const start = await callTool(ctx, user.id, 'story_atom_start', { name: 'One run', text: TEXT });
  await settled(start.run);
  const project_id = start.project_id;
  const first = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  const second = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  assert.equal(second.run, first.run);
  assert.equal(second.already_running, true);
  assert.equal((await store.list('sa_runs', { project_id })).filter(r => r.kind === 'pregraph_build').length, 1);
  release();
  await settled(first.run);
  assert.equal((await callTool(ctx, user.id, 'story_atom_run', { run: first.run })).graph_status, 'satisfied');
});

test('a build run reports the hybrid step names, running and done', async () => {
  assert.deepEqual(ENGINE_STEPS.pregraph_build, [...HYBRID_STEPS]);
  assert.deepEqual(ENGINE_STEPS.pregraph_recovery, [...HYBRID_STEPS]);
  assert.deepEqual(ENGINE_STEPS.addsource_build, [...HYBRID_STEPS]);
  assert.equal(ENGINE_STEPS.timegraph_build, undefined, 'the retired stage kinds report no steps');
  assert.equal(ENGINE_STEPS.graphbinding_build, undefined);
  const log = [];
  const { user, ctx, project_id } = await builtProject(log, 'Steps');
  const started = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  assert.deepEqual(started.steps, [...HYBRID_STEPS]);
  assert.deepEqual((await callTool(ctx, user.id, 'story_atom_run', { run: started.run })).steps, started.steps);
  await settled(started.run);
  const done = await callTool(ctx, user.id, 'story_atom_run', { run: started.run });
  assert.deepEqual(done.steps, [...HYBRID_STEPS]);
  assert.deepEqual(done.result.step_sequence, [...HYBRID_STEPS]);
});
