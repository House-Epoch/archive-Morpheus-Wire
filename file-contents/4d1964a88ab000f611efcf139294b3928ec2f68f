import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { callTool, TOOLS } from '../../service/sa/tools.mjs';
import { settled } from '../../service/sa/runs.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser } from '../../service/sa/projects.mjs';
import { CONFIG } from '../../pregraph/pregraph.mjs';

const root = new URL('../../skills/', import.meta.url);
// Fixture answers in each call's own form (the engine reads them as given).
const ANSWERS = { binding_time_of_day: '{"changes":[],"groups":[]}' };
const fixture = () => {
  const calls = [];
  return { calls, config: { build: 'legacy', provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0, waitPollMs: 5,
    callModel: async ({ callType }) => { calls.push(callType); return { text: ANSWERS[callType] ?? '{"action":"Ren waits by the door."}', input: 1, output: 1 }; } } };
};
async function freshProject(config) {
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'EJ' });
  const ctx = { store, deps: { pregraphConfig: config } };
  const start = await callTool(ctx, user.id, 'story_atom_start', { name: 'Skills', text: 'Ren waits by the door.\n\nThe rain stops.' });
  await settled(start.run);
  return { store, user: user.id, ctx, project_id: start.project_id };
}
const runOf = async (ctx, user, started) => { await settled(started.run); return callTool(ctx, user, 'story_atom_run', { run: started.run }); };

test('every sa-* skill has its own SKILL.md and execution folder, and runs behind a Story Atom tool', () => {
  const tools = { 'sa-timegraph': 'story_atom_timegraph_start', 'sa-graphbinding': 'story_atom_graphbinding_start',
    'sa-graphnote': 'story_atom_graph_note_inbox', 'sa-addsource': 'story_atom_addsource_build', 'sa-enrich': 'story_atom_enrich_start' };
  for (const [skill, tool] of Object.entries(tools)) {
    assert.ok(existsSync(new URL(`${skill}/SKILL.md`, root)), `${skill}/SKILL.md`);
    assert.ok(existsSync(new URL(`${skill}/run/`, root)), `${skill}/run/`);
    assert.ok(TOOLS.some(t => t.name === tool), tool);
  }
});

test('sa-timegraph runs the Time Graph alone; sa-graphbinding then runs Binding alone', async () => {
  const { calls, config } = fixture();
  const { ctx, user, project_id } = await freshProject(config);
  const tg = await runOf(ctx, user, await callTool(ctx, user, 'story_atom_timegraph_start', { project_id }));
  assert.equal(tg.status, 'done', JSON.stringify(tg.error ?? null));
  assert.equal(tg.kind, 'timegraph_build');
  assert.equal(tg.result.stage1_done, true);
  assert.deepEqual([...new Set(calls)], ['time_graph']);
  calls.length = 0;
  const gb = await runOf(ctx, user, await callTool(ctx, user, 'story_atom_graphbinding_start', { project_id }));
  assert.equal(gb.status, 'done', JSON.stringify(gb.error ?? null));
  assert.equal(gb.result.binding_done, true);
  assert.ok(calls.length && calls.every(c => c.startsWith('binding_')), calls.join(','));
});

test('sa-addsource inserts the source and builds only its new time points', async () => {
  const { calls, config } = fixture();
  const { store, ctx, user, project_id } = await freshProject(config);
  await runOf(ctx, user, await callTool(ctx, user, 'story_atom_pregraph_start', { project_id }));
  const before = (await store.list('sa_time_points', { project_id })).map(t => t.id);
  calls.length = 0;
  const added = await runOf(ctx, user, await callTool(ctx, user, 'story_atom_addsource_build', { project_id, text: 'Mara opens the door.', after_time_point: before[0] }));
  assert.equal(added.status, 'done', JSON.stringify(added.error ?? null));
  assert.ok(added.result.added_time_points.length >= 1);
  assert.ok(added.result.added_time_points.every(id => !before.includes(id)));
  assert.ok(calls.includes('time_graph'));
});

test('one engine run per project across the sa-* build tools', async () => {
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const config = { build: 'legacy', provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0, waitPollMs: 5,
    callModel: async () => { await gate; return { text: '{"action":"A person waits."}', input: 1, output: 1 }; } };
  const { ctx, user, project_id } = await freshProject(config);
  const first = await callTool(ctx, user, 'story_atom_timegraph_start', { project_id });
  const second = await callTool(ctx, user, 'story_atom_pregraph_start', { project_id });
  assert.equal(second.run, first.run);
  assert.equal(second.already_running, true);
  release();
  await settled(first.run);
});

test('sa-graphbinding drives a fresh project through inverted_collision_binding then parallel_2_wave_micro and reports both', async () => {
  const calls = [];
  // main's PLAN-010 CONFIG (effort low, one pass, noCodeMerges, collision buckets, two-wave locations) with a fixture model
  const config = { ...CONFIG, build: 'legacy', provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0, waitPollMs: 5,
    callModel: async ({ callType }) => {
      calls.push(callType);
      const text = callType === 'time_graph' ? '{"characters":["Ren"],"locations":["Harbor Office"],"action":"Ren waits by the door."}'
        : callType === 'binding_time_of_day' ? '{"changes":[],"groups":[]}' : '{}';
      return { text, input: 1, output: 1 };
    } };
  const { store, ctx, user, project_id } = await freshProject(config);
  const tg = await runOf(ctx, user, await callTool(ctx, user, 'story_atom_timegraph_start', { project_id }));
  assert.equal(tg.status, 'done', JSON.stringify(tg.error ?? null));
  assert.ok((await store.list('sa_nodes', { project_id })).some(n => n.kind === 'locations'), 'the Time Graph wrote a location');
  calls.length = 0;
  const started = await callTool(ctx, user, 'story_atom_graphbinding_start', { project_id });
  assert.deepEqual(started.steps, ['inverted_collision_binding', 'parallel_2_wave_micro']);
  const gb = await runOf(ctx, user, started);
  assert.equal(gb.status, 'done', JSON.stringify(gb.error ?? null));
  assert.deepEqual(gb.result.step_sequence, ['inverted_collision_binding', 'parallel_2_wave_micro']);
  assert.equal(gb.result.step_stats.inverted_collision_binding.characters.step, 'inverted_collision_binding');
  const micro = gb.result.step_stats.parallel_2_wave_micro;
  assert.equal(micro.step, 'parallel_2_wave_micro');
  assert.deepEqual(micro.step_sequence, ['inverted_collision_binding', 'parallel_2_wave_micro']);
  assert.ok(micro.wave1_calls >= 1, 'wave 1 ran one micro-call per location');
  assert.ok(Array.isArray(micro.world_nodes_guarded), 'the Planetary Guard reports its world nodes');
  assert.ok(!calls.some(c => /mergecheck/.test(c)), 'code name-merges stay off by default (noCodeMerges)');
});

test('story_atom_pregraph_start runs time_graph and then the same binding execution, with the same step stats', async () => {
  const config = { ...CONFIG, build: 'legacy', provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0, waitPollMs: 5,
    callModel: async ({ callType }) => ({ input: 1, output: 1, text: callType === 'time_graph' ? '{"characters":["Ren"],"locations":["Harbor Office"]}'
      : callType === 'binding_time_of_day' ? '{"changes":[],"groups":[]}' : '{}' }) };
  const { ctx, user, project_id } = await freshProject(config);
  const run = await runOf(ctx, user, await callTool(ctx, user, 'story_atom_pregraph_start', { project_id }));
  assert.equal(run.status, 'done', JSON.stringify(run.error ?? null));
  assert.deepEqual(run.result.step_sequence, ['time_graph', 'inverted_collision_binding', 'parallel_2_wave_micro']);
  assert.ok(run.result.step_stats.time_graph.time_points >= 1);
  assert.equal(run.result.step_stats.inverted_collision_binding.characters.step, 'inverted_collision_binding');
  assert.equal(run.result.step_stats.parallel_2_wave_micro.step, 'parallel_2_wave_micro');
});
