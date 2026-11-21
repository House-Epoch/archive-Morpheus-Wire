import test from 'node:test';
import assert from 'node:assert/strict';
import { callTool, TOOLS } from '../../service/sa/tools.mjs';
import { settled } from '../../service/sa/runs.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

test('Story Atom exposes an owner-scoped durable pregraph run and truthful canonical status', async () => {
  const { store, user, project_id } = await projectWithTimePoints(1);
  const config = {
    build: 'legacy', provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0,
    callModel: async () => ({ text: '{"action":"A person waits."}', input: 1, output: 1 }),
  };
  const ctx = { store, deps: { pregraphConfig: config } };
  assert.ok(TOOLS.some(tool => tool.name === 'story_atom_pregraph_start'));

  await assert.rejects(callTool(ctx, 'user_other', 'story_atom_pregraph_start', { project_id }), /NO_SUCH_PROJECT/);
  assert.equal((await store.list('sa_runs')).length, 0, 'unauthorized start creates no run row');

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
  const { store, user, project_id } = await projectWithTimePoints(1);
  const config = {
    build: 'legacy', provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0,
    callModel: async () => ({ text: '{"time_points":[{"time_point":"time_point_0001"}]}', input: 1, output: 1 }),
  };
  const ctx = { store, deps: { pregraphConfig: config } };
  const started = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  await settled(started.run);

  const final = await callTool(ctx, user.id, 'story_atom_run', { run: started.run });
  assert.equal(final.done, true, 'the cursor workflow finished');
  assert.equal(final.workflow_graph_status, 'satisfied');
  assert.equal(final.graph_status, 'empty', 'a completed cursor does not prove story rows were saved');
  assert.equal(final.graph_readback.status, 'empty');
  assert.equal(final.graph_readback.counts.nodes, 0);
  assert.equal(final.graph_readback.counts.time_points, 1);
});

test('graph recovery rebuilds the same project from succeeded task receipts with zero provider calls', async () => {
  const { store, user, project_id } = await projectWithTimePoints(0);
  const source_text = 'A person waits by the door.';
  const { addSource, segmentSource } = await import('../../service/sa/sources.mjs');
  const source = await addSource(store, { project_id, text: source_text, created_by: user.id });
  await segmentSource(store, project_id, source.id);
  let providerCalls = 0;
  const config = { build: 'legacy', provider: 'openai', openaiKey: '', stage1Batch: 1, stage1Retries: 0,
    callModel: async () => { providerCalls++; return { text: '{"action":"A person waits by the door."}', input: 1, output: 1 }; } };
  const ctx = { store, deps: { pregraphConfig: config } };
  assert.ok(TOOLS.some(tool => tool.name === 'story_atom_pregraph_recover'));
  const initial = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  await settled(initial.run);
  const original = await callTool(ctx, user.id, 'story_atom_run', { run: initial.run });
  assert.equal(original.graph_status, 'satisfied');
  assert.ok(providerCalls > 0);
  const savedCalls = providerCalls;

  const nodes = await store.list('sa_nodes', { project_id });
  await store.bulkRemove('sa_edges', await store.list('sa_edges', { project_id }));
  await store.bulkRemove('sa_node_versions', await store.list('sa_node_versions', { project_id }));
  await store.bulkRemove('sa_nodes', nodes);
  await store.bulkRemove('sa_time_points', await store.list('sa_time_points', { project_id }));
  await store.bulkRemove('sa_sources', await store.list('sa_sources', { project_id }));
  assert.equal((await callTool(ctx, user.id, 'story_atom_graph_readback', { project_id })).status, 'empty');

  const recovery = await callTool(ctx, user.id, 'story_atom_pregraph_recover', { project_id, source_run_id: 'pg_1234abcd', source_text, source_name: 'story.txt' });
  assert.equal(recovery.kind, 'pregraph_recovery');
  await settled(recovery.run);
  const recovered = await callTool(ctx, user.id, 'story_atom_run', { run: recovery.run });
  assert.equal(recovered.status, 'done', JSON.stringify(recovered.error ?? null));
  assert.equal(recovered.graph_status, 'satisfied', JSON.stringify(recovered));
  assert.equal(recovered.result.recovery_of, 'pg_1234abcd');
  assert.ok(recovered.graph_readback.counts.nodes > 0);
  assert.equal((await store.list('sa_sources', { project_id })).length, 1);
  assert.equal((await store.list('sa_time_points', { project_id })).length, 1);
  assert.equal(providerCalls, savedCalls, 'all model results came from the durable task ledger');
  await assert.rejects(callTool(ctx, 'user_other', 'story_atom_pregraph_recover', { project_id, source_run_id: 'pg_1234abcd' }), /NO_SUCH_PROJECT/);
});

test('graph recovery fails its shadow preflight on a missing saved task before touching the project', async () => {
  const { store, user, project_id } = await projectWithTimePoints(0);
  const { addSource, segmentSource } = await import('../../service/sa/sources.mjs');
  const source = await addSource(store, { project_id, text: 'A person waits by the door.', created_by: user.id });
  await segmentSource(store, project_id, source.id);
  let providerCalls = 0;
  const config = { build: 'legacy', provider: 'openai', openaiKey: '', stage1Batch: 1, stage1Retries: 0,
    callModel: async () => { providerCalls++; return { text: '{"action":"A person waits by the door."}', input: 1, output: 1 }; } };
  const ctx = { store, deps: { pregraphConfig: config } };
  const initial = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  await settled(initial.run);
  const savedCalls = providerCalls;
  const task = (await store.list('sa_provider_tasks', { project_id }))[0];
  assert.ok(task?.task_key);
  await store.remove('sa_provider_tasks', { project_id, task_key: task.task_key });
  await store.bulkRemove('sa_edges', await store.list('sa_edges', { project_id }));
  await store.bulkRemove('sa_node_versions', await store.list('sa_node_versions', { project_id }));
  await store.bulkRemove('sa_nodes', await store.list('sa_nodes', { project_id }));

  await assert.rejects(callTool(ctx, user.id, 'story_atom_pregraph_recover', { project_id, source_run_id: 'pg_9876abcd' }), /GRAPH_RECOVERY_CACHE_INCOMPLETE/);
  assert.equal((await store.list('sa_nodes', { project_id })).length, 0);
  assert.equal((await store.list('sa_edges', { project_id })).length, 0);
  assert.equal((await store.list('sa_time_points', { project_id })).length, 1);
  assert.equal(providerCalls, savedCalls, 'recovery never submits a missing task to a provider');
});

test('recovery refuses incomplete receipts before changing the owned project', async () => {
  const { store, user, project_id } = await projectWithTimePoints(0);
  let providerCalls = 0;
  const ctx = { store, deps: { pregraphConfig: { build: 'legacy', provider: 'openai', openaiKey: '',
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
  const { createMemoryStore } = await import('../../service/sa/store/memory.mjs');
  const { createUser } = await import('../../service/sa/projects.mjs');
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'EJ' });
  const calls = [];
  const config = {
    build: 'legacy', provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0, waitPollMs: 5,
    callModel: async ({ callType }) => { calls.push(callType); return { text: '{"action":"Ren waits by the door."}', input: 1, output: 1 }; },
  };
  const ctx = { store, deps: { pregraphConfig: config } };

  // The source is still being cut when the build starts: the build waits on Story Atom's own cursor.
  const start = await callTool(ctx, user.id, 'story_atom_start', { name: 'Fresh build', text: 'Ren waits by the door.\n\nThe rain stops.' });
  const build = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id: start.project_id });
  assert.equal(build.status, 'running');
  await settled(start.run);
  await settled(build.run);

  const final = await callTool(ctx, user.id, 'story_atom_run', { run: build.run });
  assert.equal(final.status, 'done', JSON.stringify(final.error ?? null));
  assert.equal(final.graph_status, 'satisfied');
  assert.ok(final.result.time_points >= 1, 'the Time Graph ran over the cut source');
  assert.ok(calls.length >= 1, 'the model was called by Story Atom itself');
  const next = await callTool(ctx, user.id, 'story_atom_next', { project_id: start.project_id });
  assert.ok(next.done === true || next.graph_done === true, 'canonical readback reports the graph done');
});

test('a second build start on the same project returns the build already running', async () => {
  const { store, user, project_id } = await projectWithTimePoints(1);
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const config = {
    build: 'legacy', provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0,
    callModel: async () => { await gate; return { text: '{"action":"A person waits."}', input: 1, output: 1 }; },
  };
  const ctx = { store, deps: { pregraphConfig: config } };
  const first = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  const second = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  assert.equal(second.run, first.run);
  assert.equal(second.already_running, true);
  assert.equal((await store.list('sa_runs')).filter(r => r.kind === 'pregraph_build').length, 1);
  release();
  await settled(first.run);
  assert.equal((await callTool(ctx, user.id, 'story_atom_run', { run: first.run })).graph_status, 'satisfied');
});

test('a build run reports the PLAN-010 step names, running and done', async () => {
  const { PREGRAPH_STEPS } = await import('../../pregraph/pregraph.mjs');
  const { BINDING_STEPS } = await import('../../pregraph/skill/binding.mjs');
  const { ENGINE_STEPS } = await import('../../service/sa/runs.mjs');
  assert.deepEqual(ENGINE_STEPS.pregraph_build, [...PREGRAPH_STEPS]);
  assert.deepEqual(ENGINE_STEPS.addsource_build, [...PREGRAPH_STEPS]);
  assert.deepEqual(ENGINE_STEPS.graphbinding_build, [...BINDING_STEPS]);
  const { store, user, project_id } = await projectWithTimePoints(1);
  const config = { build: 'legacy', provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0,
    callModel: async () => ({ text: '{"action":"A person waits."}', input: 1, output: 1 }) };
  const ctx = { store, deps: { pregraphConfig: config } };
  const started = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id });
  assert.deepEqual(started.steps, ['time_graph', 'inverted_collision_binding', 'parallel_2_wave_micro']);
  assert.deepEqual((await callTool(ctx, user.id, 'story_atom_run', { run: started.run })).steps, started.steps);
  await settled(started.run);
  const done = await callTool(ctx, user.id, 'story_atom_run', { run: started.run });
  assert.deepEqual(done.steps, started.steps);
  assert.deepEqual(done.result.steps, started.steps);
});
