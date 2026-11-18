import assert from 'node:assert/strict';
import { once } from 'node:events';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import express from 'express';
import { createV2Router } from './v2-routes.mjs';
import { createV2CompositionStore } from './v2-store.mjs';

// PLAN-022 IA: authored output order is story.presentation_plan/1, refused on a stale revision; an expired media link refreshes
// through its asset id.

async function storeWithBeats(t) {
  const dataDir = await mkdtemp(path.join(os.tmpdir(), 'studio-plan-'));
  t.after(() => rm(dataDir, { recursive: true, force: true }));
  const store = createV2CompositionStore({ dataDir, env: {}, localVault: true });
  const project = await store.createProject('Plan fixture');
  const file = path.join(dataDir, 'v2-store', 'projects', project.project_id + '.json');
  const saved = JSON.parse(await readFile(file, 'utf8'));
  saved.story.timePoints = [
    { tp_id: 'tp_0001', ordinal: 0, label: 'Pier', duration_seconds: 5, duration_source: 'model_estimate', timeAnchorMode: 'opus_context' },
    { tp_id: 'tp_0002', ordinal: 1, label: 'Door', duration_seconds: 4, duration_source: 'model_estimate', timeAnchorMode: 'opus_context' },
    { tp_id: 'tp_0003', ordinal: 2, label: 'Chart', duration_seconds: 3, duration_source: 'model_estimate', timeAnchorMode: 'opus_context' },
  ];
  await writeFile(file, JSON.stringify(saved));
  return { store, project: saved };
}

test('saving an output order writes a valid story.presentation_plan/1 and refuses a stale revision', async (t) => {
  const { store, project } = await storeWithBeats(t);
  const output = project.outputs[0];
  const { plan } = await store.savePresentationPlan(project.project_id, { outputWorkspaceId: output.id, order: ['tp_0003', 'tp_0001', 'tp_0002'], expectedRevision: 0 }, 'fixture-owner');
  assert.equal(plan.contract, 'story.presentation_plan/1');
  assert.equal(plan.planRevision, 1);
  assert.equal(plan.medium, output.output);
  assert.deepEqual(plan.items.map(i => i.tpSpan[0]), ['tp_0003', 'tp_0001', 'tp_0002']);
  assert.deepEqual(plan.items.map(i => i.orderIndex), [0, 1, 2]);
  assert.deepEqual(plan.items.map(i => i.duration_seconds), [3, 5, 4]);

  await assert.rejects(store.savePresentationPlan(project.project_id, { outputWorkspaceId: output.id, order: ['tp_0001', 'tp_0002', 'tp_0003'], expectedRevision: 0 }, 'fixture-owner'),
    { message: 'presentation_plan_revision_conflict' });
  await assert.rejects(store.savePresentationPlan(project.project_id, { outputWorkspaceId: output.id, order: ['tp_0001', 'tp_0001'], expectedRevision: 1 }, 'fixture-owner'),
    { message: 'presentation_order_invalid' });
  await assert.rejects(store.savePresentationPlan(project.project_id, { outputWorkspaceId: 'ws_missing', order: ['tp_0001'] }, 'fixture-owner'),
    { message: 'output_workspace_not_found' });

  const second = await store.savePresentationPlan(project.project_id, { outputWorkspaceId: output.id, order: ['tp_0001', 'tp_0002', 'tp_0003'], expectedRevision: 1 }, 'fixture-owner');
  assert.equal(second.plan.planRevision, 2);
  const overview = await store.buildOverviewPayload(project.project_id, 'fixture-owner');
  assert.equal(overview.presentation_plans[output.id].planRevision, 2);
});

test('an expired asset link is refreshed through its asset id, for the owner only', async (t) => {
  const projectId = 'project_one';
  const owner = { authorization: 'Bearer owner' };
  const other = { authorization: 'Bearer other' };
  let clock = 1_000_000_000;
  const app = express();
  app.use('/studio-api/v2', createV2Router({
    now: () => clock,
    personFor: async (req) => {
      const auth = req.get('authorization');
      if (auth === owner.authorization) return { id: 'owner' };
      if (auth === other.authorization) return { id: 'other' };
      throw Object.assign(new Error('unauthorized'), { status: 401 });
    },
    canonicalProjectId: async (person, id) => {
      if (person.id !== 'owner' || id !== projectId) throw Object.assign(new Error('not_found'), { status: 404 });
      return projectId;
    },
    v2Store: {
      readAsset: async (id, assetId) => (id === projectId && assetId === 'still.png' ? { bytes: Buffer.from('fixture'), contentType: 'image/png' } : null),
    },
  }));
  const server = app.listen(0, '127.0.0.1');
  t.after(() => new Promise((resolve) => server.close(resolve)));
  await once(server, 'listening');
  const base = 'http://127.0.0.1:' + server.address().port;
  const refresh = (asset, headers) => fetch(base + '/studio-api/v2/projects/' + projectId + '/assets/' + asset + '/url', { headers });

  const first = await (await refresh('still.png', owner)).json();
  assert.equal(first.assetId, 'still.png');
  assert.match(first.url, /^\/studio-api\/v2\/projects\/project_one\/assets\/still\.png\?expires=\d+&principal=owner&signature=[\w-]{43}$/);
  assert.equal((await fetch(base + first.url)).status, 200);

  clock += 301_000; // the five-minute grant has expired
  assert.equal((await fetch(base + first.url)).status, 401);
  const again = await (await refresh('still.png', owner)).json();
  assert.notEqual(again.url, first.url);
  assert.equal((await fetch(base + again.url)).status, 200);

  assert.equal((await refresh('missing.png', owner)).status, 404);
  assert.equal((await refresh('still.png', other)).status, 404);
  assert.equal((await refresh('still.png', {})).status, 401);
});
