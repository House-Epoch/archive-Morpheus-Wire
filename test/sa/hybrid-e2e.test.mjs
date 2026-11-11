// Integration: the REAL hybrid chain (input, runner, engine, writer, enrichment) driven through the tools, no stand-ins for
// those modules. Only the model is faked (config.callModel answers every hybrid schema with schema-shaped JSON).
import test from 'node:test';
import assert from 'node:assert/strict';
import { callTool } from '../../service/sa/tools.mjs';
import { settled } from '../../service/sa/runs.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser } from '../../service/sa/projects.mjs';
import { KINDS } from '../../service/sa/hybrid/engine.mjs';
import { SCRIPT, fakeModel } from '../helpers/hybrid_fake.mjs';

const isBack = c => /^hybrid_w(3|4|4b|5)_/.test(c.callType);

async function poll(ctx, user, run) {
  await settled(run);
  return callTool(ctx, user, 'story_atom_run', { run });
}

test('real hybrid chain through the tools: build, read tools, forced enrichment reruns back waves only', async () => {
  const store = createMemoryStore(), log = [];
  const user = (await createUser(store, { name: 'E2E' })).id;
  const config = { build: 'hybrid', provider: 'openai', openaiKey: 'fixture-only', stage1Batch: 1, stage1Retries: 0, waitPollMs: 5, callModel: fakeModel(log) };
  const ctx = { store, deps: { pregraphConfig: config } };

  // ingest ~40 time points through the tool path
  const start = await callTool(ctx, user, 'story_atom_start', { name: 'Julie start', text: SCRIPT.slice(0, 4200) });
  const ingest = await poll(ctx, user, start.run);
  assert.equal(ingest.status, 'done', JSON.stringify(ingest.error ?? null));
  const project_id = start.project_id;
  const tps = (await store.list('sa_time_points', { project_id })).sort((a, b) => a.order - b.order);
  assert.ok(tps.length >= 30 && tps.length <= 60, 'time points: ' + tps.length);

  // build
  const started = await callTool(ctx, user, 'story_atom_pregraph_start', { project_id });
  assert.equal(started.kind, 'pregraph_build');
  const done = await poll(ctx, user, started.run);
  assert.equal(done.status, 'done', JSON.stringify(done.error ?? null));
  assert.equal(done.graph_status, 'satisfied');
  assert.equal(done.result.build, 'hybrid');
  assert.equal(done.result.failed, 0, JSON.stringify(done.result.failed_calls));
  assert.equal(done.result.time_points, tps.length);
  assert.equal(log.filter(c => c.callType === 'hybrid_w1_time_graph').length, Math.ceil(tps.length / 4), 'W1 batches four time points per call');
  assert.ok((await callTool(ctx, user, 'story_atom_next', { project_id })).done);
  assert.equal((await store.list('sa_provider_tasks', { project_id })).filter(r => r.state !== 'succeeded').length, 0);

  // read tools return people, places, wardrobe, staging
  const cards = await callTool(ctx, user, 'story_atom_graph', { project_id, mode: 'cards' });
  assert.ok(JSON.stringify(cards).includes('Anna'), 'the roster person is in the cards');
  const nodes = await store.list('sa_nodes', { project_id });
  assert.ok(new Set(nodes.map(n => n.kind)).size >= 30, 'kinds written: ' + [...new Set(nodes.map(n => n.kind))].join(','));
  const person = nodes.find(n => n.kind === 'characters');
  assert.ok(person, 'a character node exists');
  const node = await callTool(ctx, user, 'story_atom_node', { project_id, node: person.id });
  assert.ok(JSON.stringify(node).includes('Anna'));
  const win = await callTool(ctx, user, 'story_atom_window', { project_id, from: tps[0].id, to: tps[7].id });
  const w = JSON.stringify(win);
  assert.ok(w.includes('Anna'), 'window: people');
  assert.ok(/House|Kitchen/.test(w), 'window: places');
  assert.ok(/red coat|coat/.test(w), 'window: wardrobe');
  assert.ok(/staging|screen|posture/.test(w), 'window: staging');

  // forced enrichment: front waves are receipts, back waves are new calls
  const before = log.length;
  const en = await callTool(ctx, user, 'story_atom_enrich_start', { project_id, force: true });
  const enDone = await poll(ctx, user, en.run);
  assert.equal(enDone.status, 'done', JSON.stringify(enDone.error ?? null));
  assert.equal(enDone.result.enrichment.mode, 'hybrid');
  assert.equal(enDone.result.enrichment.front_calls, 0, 'front waves are receipts');
  assert.equal(enDone.result.enrichment.failed_calls, 0);
  const rerun = log.slice(before);
  assert.ok(rerun.length > 0);
  assert.ok(rerun.every(isBack), 'only back waves call again: ' + [...new Set(rerun.map(c => c.callType))].join(','));
  assert.equal(enDone.result.enrichment.calls, rerun.length);
  assert.deepEqual(Object.keys(enDone.result.enrichment.kinds), KINDS);
});
