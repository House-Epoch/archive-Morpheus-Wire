// Phase 4 (Morpheus Wire Simplification Plan) — the pregraph trust gate. An end-to-end ingest of sample
// material builds its graph in a staging project flagged untrusted: the canonical project provably
// holds nothing until the single promote action copies the reviewed staging graph into it, and the
// content is present after. The model is the hybrid fake (fixture provider, zero spend).
import test from 'node:test';
import assert from 'node:assert/strict';
import { callTool } from '../../service/sa/tools.mjs';
import { settled } from '../../service/sa/runs.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser } from '../../service/sa/projects.mjs';
import { readGraph } from '../../service/sa/reads.mjs';
import { SCRIPT, fakeModel } from '../helpers/hybrid_fake.mjs';

async function poll(ctx, user, run) {
  await settled(run);
  return callTool(ctx, user, 'story_atom_run', { run });
}

test('pregraph trust gate: staging build is absent from canonical until promote, present after', async () => {
  const store = createMemoryStore(), log = [];
  const user = (await createUser(store, { name: 'Gate' })).id;
  const config = { build: 'hybrid', provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0, waitPollMs: 5, callModel: fakeModel(log) };
  const ctx = { store, deps: { pregraphConfig: config } };

  const staged = await callTool(ctx, user, 'story_atom_pregraph_stage', { name: 'Julie gated' });
  const canon = staged.canonical_project_id, staging = staged.staging_project_id;
  assert.ok(canon && staging && canon !== staging, JSON.stringify(staged));

  // The project list labels trust, so no consumer mistakes staging for story truth.
  const list = await callTool(ctx, user, 'story_atom_projects', { action: 'list' });
  assert.equal(list.projects.find(p => p.project_id === staging)?.trust, 'staging');
  assert.equal(list.projects.find(p => p.project_id === staging)?.staging_of, canon);
  assert.equal(list.projects.find(p => p.project_id === canon)?.trust, 'canonical');

  // Ingest + build entirely inside the staging project.
  const start = await callTool(ctx, user, 'story_atom_start', { project_id: staging, text: SCRIPT.slice(0, 4200) });
  assert.equal((await poll(ctx, user, start.run)).status, 'done');
  const built = await callTool(ctx, user, 'story_atom_pregraph_start', { project_id: staging });
  const done = await poll(ctx, user, built.run);
  assert.equal(done.status, 'done', JSON.stringify(done.error ?? null));
  assert.equal(done.graph_status, 'satisfied');

  // Canonical provably empty while staging holds the built graph.
  const st = await callTool(ctx, user, 'story_atom_pregraph_staging_status', { project_id: staging });
  assert.equal(st.trust, 'staging');
  assert.ok(st.counts.nodes > 0 && st.counts.time_points > 0 && st.counts.sources > 0, JSON.stringify(st.counts));
  assert.deepEqual(st.canonical_counts, { sources: 0, time_points: 0, nodes: 0, edges: 0 });
  assert.equal((await readGraph(store, canon)).nodes.length, 0);
  assert.equal((await callTool(ctx, user, 'story_atom_graph_readback', { project_id: canon })).status, 'empty');

  // Promote: the one copy path. Canonical gains exactly the staging graph.
  const promoted = await callTool(ctx, user, 'story_atom_pregraph_promote', { project_id: staging });
  assert.equal(promoted.copied.nodes, st.counts.nodes);
  assert.equal(promoted.copied.time_points, st.counts.time_points);
  assert.equal(promoted.canonical_counts.nodes, st.counts.nodes);
  assert.equal((await readGraph(store, canon)).nodes.length, st.counts.nodes);
  const cards = await callTool(ctx, user, 'story_atom_graph', { project_id: canon, mode: 'cards' });
  assert.ok(JSON.stringify(cards).includes('Anna'), 'the built cast is in the canonical graph after promotion');
  const st2 = await callTool(ctx, user, 'story_atom_pregraph_staging_status', { project_id: staging });
  assert.ok(st2.promoted_at, 'the staging project is stamped promoted');

  // Promotion is one-shot, and only staging projects promote.
  await assert.rejects(() => callTool(ctx, user, 'story_atom_pregraph_promote', { project_id: staging }), /STAGING_ALREADY_PROMOTED/);
  await assert.rejects(() => callTool(ctx, user, 'story_atom_pregraph_promote', { project_id: canon }), /NOT_A_STAGING_PROJECT/);
});

test('promote refuses a canonical target that already holds graph content, and leaks nothing', async () => {
  const store = createMemoryStore();
  const user = (await createUser(store, { name: 'Gate2' })).id;
  const ctx = { store, deps: { pregraphConfig: {} } };
  const staged = await callTool(ctx, user, 'story_atom_pregraph_stage', { name: 'Occupied' });
  await store.insert('sa_nodes', { project_id: staged.canonical_project_id, id: 'character_x', kind: 'characters', fields: {} });
  await store.insert('sa_nodes', { project_id: staged.staging_project_id, id: 'character_y', kind: 'characters', fields: {} });
  await assert.rejects(
    () => callTool(ctx, user, 'story_atom_pregraph_promote', { project_id: staged.staging_project_id }),
    /PROMOTE_TARGET_NOT_EMPTY/);
  const nodes = await store.list('sa_nodes', { project_id: staged.canonical_project_id });
  assert.deepEqual(nodes.map(n => n.id), ['character_x'], 'staging content never leaked into canonical');
});
