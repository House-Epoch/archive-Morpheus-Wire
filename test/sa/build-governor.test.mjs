// Incident 2026-10-29: a build whose provider refuses every call (401) stops at once and reads as blocked, never as a
// finished graph. Both build entry points go through the one hybrid build and its per-build governor
// (service/sa/hybrid/model-governor.mjs). Mocked fetch only.
import test from 'node:test';
import assert from 'node:assert/strict';
import { callTool } from '../../service/sa/tools.mjs';
import { settled } from '../../service/sa/runs.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser } from '../../service/sa/projects.mjs';
import { CONFIG } from '../../service/sa/hybrid/model-governor.mjs';
import { fakeModel } from '../helpers/hybrid_fake.mjs';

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
  assert.equal(p.calls, 1, `requests ${p.calls}`);   // warm-up: a refusing provider gets one request
  assert.equal(run.result.done, false);
  assert.equal(run.result.blocked, true);
  assert.equal(run.result.abort, 'auth_failed');
  assert.equal(run.workflow_graph_status, 'blocked');
  assert.equal(run.graph_status, 'blocked');
});

test('addsource build on 401 goes through the same build governor: blocked with auth_failed, bounded requests', async () => {
  // A successful hybrid build first, on the fixture model; then an add-source rebuild against a provider that
  // refuses every call. Unchanged calls replay from the provider task ledger; the first genuinely new call meets
  // the governor's warm-up, which stops the build at once.
  const log = [];
  const good = { ...CONFIG, provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0, waitPollMs: 5, callModel: fakeModel(log) };
  const { ctx, user, project_id } = await freshProject(good);
  const built = await runOf(ctx, user, await callTool(ctx, user, 'story_atom_pregraph_start', { project_id }));
  assert.equal(built.status, 'done', JSON.stringify(built.error ?? null));
  assert.equal(built.graph_status, 'satisfied');
  const p = refusing();
  ctx.deps.pregraphConfig = configWith(p.fetch);
  const run = await runOf(ctx, user, await callTool(ctx, user, 'story_atom_addsource_build', { project_id, text: 'Mara arrives with a lantern.' }));
  assert.equal(p.calls, 1, `requests ${p.calls}`);   // warm-up: a refusing provider gets one request
  assert.equal(run.result.blocked, true);
  assert.equal(run.result.done, false);
  assert.equal(run.result.abort, 'auth_failed');
  assert.equal(run.workflow_graph_status, 'blocked');
});
