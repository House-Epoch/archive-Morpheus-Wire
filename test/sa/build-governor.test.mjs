// Incident 2026-10-29: a build whose provider refuses every call (401) stops at once and reads as blocked, never as a
// finished graph. Both build tools go through the per-build governor (pregraph/governor.mjs). Mocked fetch only.
import test from 'node:test';
import assert from 'node:assert/strict';
import { callTool } from '../../service/sa/tools.mjs';
import { settled } from '../../service/sa/runs.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser } from '../../service/sa/projects.mjs';
import { CONFIG } from '../../pregraph/pregraph.mjs';
import { GOVERNOR_DEFAULTS } from '../../pregraph/governor.mjs';

const refusing = () => {
  const p = { calls: 0 };
  p.fetch = async () => { p.calls++; return new Response(JSON.stringify({ error: { message: 'unauthorized' } }), { status: 401, headers: { 'content-type': 'application/json' } }); };
  return p;
};
const configWith = fetch => ({ ...CONFIG, provider: 'openai', openaiKey: 'fixture-only', openaiBase: 'http://127.0.0.1:9/v1', fetch, stage1Batch: 1, waitPollMs: 5, defs: null });
const TEXT = Array.from({ length: 24 }, (_, i) => `Ren waits by door ${i + 1}.`).join('\n\n');

async function freshProject(config) {
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'EJ' });
  const ctx = { store, deps: { pregraphConfig: config } };
  const start = await callTool(ctx, user.id, 'story_atom_start', { name: 'Refused', text: TEXT });
  await settled(start.run);
  return { ctx, user: user.id, project_id: start.project_id };
}
const runOf = async (ctx, user, started) => { await settled(started.run); return callTool(ctx, user, 'story_atom_run', { run: started.run }); };

test('pregraph build on 401: at most maxInFlight requests, run reads blocked with auth_failed, never done', async () => {
  const p = refusing();
  const { ctx, user, project_id } = await freshProject(configWith(p.fetch));
  const run = await runOf(ctx, user, await callTool(ctx, user, 'story_atom_pregraph_start', { project_id }));
  assert.ok(p.calls >= 1 && p.calls <= GOVERNOR_DEFAULTS.maxInFlight, `requests ${p.calls}`);
  assert.equal(run.result.done, false);
  assert.equal(run.result.blocked, true);
  assert.equal(run.result.abort, 'auth_failed');
  assert.equal(run.workflow_graph_status, 'blocked');
  assert.equal(run.graph_status, 'blocked');
});

test('graphbinding build on 401 goes through one build governor: blocked with auth_failed, bounded requests', async () => {
  // The Time Graph first, on a fixture model; then Binding alone against a provider that refuses every call.
  const tgConfig = { ...configWith(null), callModel: async () => ({ text: '{"characters":["Ren"],"locations":["Harbor Office"],"action":"Ren waits."}', input: 1, output: 1 }) };
  const { ctx, user, project_id } = await freshProject(tgConfig);
  const tg = await runOf(ctx, user, await callTool(ctx, user, 'story_atom_timegraph_start', { project_id }));
  assert.equal(tg.status, 'done', JSON.stringify(tg.error ?? null));
  const p = refusing();
  ctx.deps.pregraphConfig = configWith(p.fetch);
  const run = await runOf(ctx, user, await callTool(ctx, user, 'story_atom_graphbinding_start', { project_id }));
  assert.ok(p.calls >= 1 && p.calls <= GOVERNOR_DEFAULTS.maxInFlight, `requests ${p.calls}`);
  assert.equal(run.result.blocked, true);
  assert.equal(run.result.done, false);
  assert.equal(run.result.abort, 'auth_failed');
  assert.equal(run.workflow_graph_status, 'blocked');
});
