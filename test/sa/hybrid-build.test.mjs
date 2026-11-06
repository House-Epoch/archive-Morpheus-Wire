import test from 'node:test';
import assert from 'node:assert/strict';
import { callTool } from '../../service/sa/tools.mjs';
import { settled } from '../../service/sa/runs.mjs';
import { HYBRID_STEPS } from '../../service/sa/hybrid/mode.mjs';
import { addSource } from '../../service/sa/sources.mjs';
import { segmentSourceIntoTokenSlices } from '../../service/sa/token-slicer.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser, createProject, getProject } from '../../service/sa/projects.mjs';

const TEXT = Array.from({ length: 12 }, (_, i) => `Ren walks to door ${i + 1}, and the rain keeps falling on the roof.`).join('\n\n');
const LEGACY_STEPS = ['time_graph', 'inverted_collision_binding', 'parallel_2_wave_micro'];

async function fresh() {
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'EJ' });
  const project = await createProject(store, { owner_id: user.id, name: 'Hybrid' });
  const source = await addSource(store, { project_id: project.id, text: TEXT, created_by: user.id });
  await segmentSourceIntoTokenSlices(store, project.id, source.id);
  return { store, user: user.id, project_id: project.id };
}

// Stand-ins for W4 (runner, engine) and W3 (writer): the build's own wiring is what is under test.
function stubs({ failed = [], gate = null } = {}) {
  const seen = { runner: null, input: null, written: null, closed: false };
  const deps = {
    makeServiceRunner: async args => {
      seen.runner = args;
      return { metrics: { waves: { w0: { calls: 2, ok: 2, failed: 0, cost_usd: 0.01, wall_ms: 5 }, w1: { calls: 3, ok: 3 - failed.length, failed: failed.length, cost_usd: 0.02, wall_ms: 7 } }, failed_calls: failed }, close: async () => { seen.closed = true; } };
    },
    runHybrid: async ({ input, runner }) => {
      seen.input = input;
      seen.runner.progress('w0'); seen.runner.progress('w1');
      if (gate) await gate;
      return { time_points: input.points.length, people: [], places: [], nodes: [], kinds: {}, tg: [], wardrobe_states: [], metrics: runner.metrics };
    },
    writeHybridGraph: async (store, project_id, graph, { input, run }) => {
      seen.written = { run, time_points: graph.time_points };
      if (!(await store.get('sa_nodes', { project_id, id: 'character_ren' }))) await store.insert('sa_nodes', { project_id, id: 'character_ren', kind: 'characters', name: 'Ren', level: 4, version: 1, fields: {}, time_points: [input.points[0].tp_id] });
      return { nodes: 1, edges: 0, versions: 1, by_kind: { characters: 1 } };
    },
  };
  return { deps, seen };
}
const config = extra => ({ build: 'hybrid', provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0, waitPollMs: 5, callModel: async () => ({ text: '{"action":"Ren waits."}', input: 1, output: 1 }), ...extra });

test('story_atom_pregraph_start in the default mode starts a hybrid run', async () => {
  const { store, user, project_id } = await fresh();
  let release; const gate = new Promise(r => { release = r; });
  const { deps, seen } = stubs({ gate });
  const ctx = { store, deps: { pregraphConfig: config(), hybridDeps: deps } };
  const started = await callTool(ctx, user, 'story_atom_pregraph_start', { project_id });
  assert.equal(started.status, 'running');
  assert.equal(started.kind, 'pregraph_build');
  assert.deepEqual(started.steps, [...HYBRID_STEPS]);
  await new Promise(r => setTimeout(r, 30));
  const live = await callTool(ctx, user, 'story_atom_run', { run: started.run });
  assert.equal(live.done, false);
  assert.deepEqual(live.steps, [...HYBRID_STEPS], 'a running hybrid build shows the hybrid steps');
  assert.equal(live.stage, 'w1', 'the stage is the last finished wave');
  assert.ok(live.job >= 2);
  release(); await settled(started.run);

  const done = await callTool(ctx, user, 'story_atom_run', { run: started.run });
  assert.equal(done.status, 'done', JSON.stringify(done.error ?? null));
  assert.equal(done.graph_status, 'satisfied', 'canonical story_atom_next agrees with a hybrid-written graph');
  assert.equal(done.graph_readback.status, 'saved');
  assert.deepEqual(done.steps, [...HYBRID_STEPS]);
  assert.equal(done.result.hybrid, true);
  assert.equal(done.result.calls, 5);
  assert.equal(done.result.failed, 0);
  assert.equal(done.result.cost_usd, 0.03);
  assert.deepEqual(done.result.wave_metrics.w0, { calls: 2, ok: 2, failed: 0, cost_usd: 0.01, wall_ms: 5 });
  assert.equal(done.result.time_points, seen.input.points.length);
  assert.equal(seen.written.run, started.run);
  assert.equal(seen.runner.project_id, project_id);
  assert.ok(seen.runner.config.providerTaskLedger, 'every call goes through the project ledger');
  assert.equal(seen.closed, true);
  assert.ok((await getProject(store, project_id)).living_stage_completed_at, 'the pass cursor is complete');
  assert.equal((await callTool(ctx, user, 'story_atom_next', { project_id })).done, true);
});

test('failed calls block the run; the next start is a retry that finishes it', async () => {
  const { store, user, project_id } = await fresh();
  const first = stubs({ failed: [{ wave: 'w1', job: 'a', error: 'timeout' }] });
  const ctx = { store, deps: { pregraphConfig: config(), hybridDeps: first.deps } };
  const a = await callTool(ctx, user, 'story_atom_pregraph_start', { project_id });
  await settled(a.run);
  const blocked = await callTool(ctx, user, 'story_atom_run', { run: a.run });
  assert.equal(blocked.graph_status, 'blocked');
  assert.equal(blocked.result.failed, 1);
  assert.equal(blocked.result.failed_calls.length, 1);
  assert.ok(!(await getProject(store, project_id)).living_stage_completed_at);

  ctx.deps.hybridDeps = stubs().deps;
  const b = await callTool(ctx, user, 'story_atom_pregraph_retry', { project_id });
  assert.equal(b.kind, 'pregraph_build');
  assert.deepEqual(b.steps, [...HYBRID_STEPS]);
  await settled(b.run);
  const healed = await callTool(ctx, user, 'story_atom_run', { run: b.run });
  assert.equal(healed.graph_status, 'satisfied');
  assert.equal(healed.result.retried_from, a.run);
});

test('a start while the hybrid build runs returns that run', async () => {
  const { store, user, project_id } = await fresh();
  let release; const gate = new Promise(r => { release = r; });
  const ctx = { store, deps: { pregraphConfig: config(), hybridDeps: stubs({ gate }).deps } };
  const first = await callTool(ctx, user, 'story_atom_pregraph_start', { project_id });
  const second = await callTool(ctx, user, 'story_atom_pregraph_start', { project_id });
  assert.equal(second.run, first.run);
  assert.equal(second.already_running, true);
  release(); await settled(first.run);
});

test('config.build = legacy runs the legacy engine with the fake model', async () => {
  const { store, user, project_id } = await fresh();
  const { deps, seen } = stubs();
  const calls = [];
  const cfg = config({ build: 'legacy', callModel: async ({ callType }) => { calls.push(callType); return { text: '{"action":"Ren waits by the door."}', input: 1, output: 1 }; } });
  const ctx = { store, deps: { pregraphConfig: cfg, hybridDeps: deps } };
  const started = await callTool(ctx, user, 'story_atom_pregraph_start', { project_id });
  assert.deepEqual(started.steps, LEGACY_STEPS);
  await settled(started.run);
  const done = await callTool(ctx, user, 'story_atom_run', { run: started.run });
  assert.equal(done.status, 'done', JSON.stringify(done.error ?? null));
  assert.equal(done.graph_status, 'satisfied');
  assert.ok(calls.length > 0, 'the legacy engine called the model');
  assert.equal(seen.runner, null, 'the hybrid was not touched');
});

test('STORY_ATOM_BUILD=legacy is the environment rollback', async () => {
  const { store, user, project_id } = await fresh();
  const { deps, seen } = stubs();
  const ctx = { store, deps: { pregraphConfig: config({ build: undefined }), hybridDeps: deps } };
  const before = process.env.STORY_ATOM_BUILD;
  process.env.STORY_ATOM_BUILD = 'legacy';
  try {
    const started = await callTool(ctx, user, 'story_atom_pregraph_start', { project_id });
    assert.deepEqual(started.steps, LEGACY_STEPS);
    await settled(started.run);
  } finally { if (before === undefined) delete process.env.STORY_ATOM_BUILD; else process.env.STORY_ATOM_BUILD = before; }
  assert.equal(seen.runner, null);
});

test('stage-only tools say they are legacy-only in the hybrid; legacy still runs them', async () => {
  const { store, user, project_id } = await fresh();
  const ctx = { store, deps: { pregraphConfig: config(), hybridDeps: stubs().deps } };
  await assert.rejects(callTool(ctx, user, 'story_atom_timegraph_start', { project_id }), /HYBRID_BUILD_IS_ONE_RUN_USE_PREGRAPH_START/);
  await assert.rejects(callTool(ctx, user, 'story_atom_graphbinding_start', { project_id }), /HYBRID_BUILD_IS_ONE_RUN_USE_PREGRAPH_START/);
  assert.equal((await store.list('sa_runs', { project_id })).filter(r => r.kind !== 'ingest_source').length, 0);
  const legacy = { store, deps: { pregraphConfig: config({ build: 'legacy' }) } };
  const tg = await callTool(legacy, user, 'story_atom_timegraph_start', { project_id });
  assert.equal(tg.kind, 'timegraph_build');
  await settled(tg.run);
});

test('story_atom_addsource_build in the hybrid adds the source and rebuilds the story through the hybrid', async () => {
  const { store, user, project_id } = await fresh();
  const { deps, seen } = stubs();
  const ctx = { store, deps: { pregraphConfig: config(), hybridDeps: deps } };
  const before = (await store.list('sa_time_points', { project_id })).length;
  const started = await callTool(ctx, user, 'story_atom_addsource_build', { project_id, text: 'Mara arrives with a lantern. She smiles at Ren.' });
  assert.equal(started.kind, 'addsource_build');
  assert.deepEqual(started.steps, [...HYBRID_STEPS]);
  await settled(started.run);
  const done = await callTool(ctx, user, 'story_atom_run', { run: started.run });
  assert.equal(done.status, 'done', JSON.stringify(done.error ?? null));
  assert.ok(done.result.added_time_points.length >= 1);
  assert.equal(seen.input.points.length, before + done.result.added_time_points.length);
  assert.equal(done.graph_status, 'satisfied');
});

test('a hybrid build with no source stops with HYBRID_SOURCE_MISSING', async () => {
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'EJ' });
  const project = await createProject(store, { owner_id: user.id, name: 'Empty' });
  const ctx = { store, deps: { pregraphConfig: config(), hybridDeps: stubs().deps } };
  const started = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id: project.id });
  await settled(started.run);
  const run = await callTool(ctx, user.id, 'story_atom_run', { run: started.run });
  assert.deepEqual([run.status, run.error, run.graph_status], ['failed', 'HYBRID_SOURCE_MISSING', 'failed']);
});

test('a hybrid build started while the source is still being cut waits for the ingest', async () => {
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'EJ' });
  const { deps, seen } = stubs();
  const ctx = { store, deps: { pregraphConfig: config(), hybridDeps: deps } };
  const start = await callTool(ctx, user.id, 'story_atom_start', { name: 'Fresh', text: TEXT });
  const build = await callTool(ctx, user.id, 'story_atom_pregraph_start', { project_id: start.project_id });
  await settled(start.run); await settled(build.run);
  const run = await callTool(ctx, user.id, 'story_atom_run', { run: build.run });
  assert.equal(run.status, 'done', JSON.stringify(run.error ?? null));
  assert.ok(seen.input.points.length >= 1);
});
