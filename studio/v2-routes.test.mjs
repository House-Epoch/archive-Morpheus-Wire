import assert from 'node:assert/strict';
import { once } from 'node:events';
import { mkdtemp, rm } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import express from 'express';
import { createV2Router } from './v2-routes.mjs';
import { createV2CompositionStore } from './v2-store.mjs';

test('Studio checks project membership and returns time-limited browser asset grants', async (t) => {
  const projectId = 'project_one';
  const projectPath = '/studio-api/v2/projects/' + projectId;
  const assetPath = projectPath + '/assets/still.png';
  const firstAccount = { authorization: 'Bearer fixture-one' };
  const secondAccount = { authorization: 'Bearer fixture-two' };
  const writes = [];
  let clock = 1000000000;
  const app = express();
  app.use('/studio-api/v2', createV2Router({
    now: () => clock,
    personFor: async (req) => {
      const auth = req.get('authorization');
      if (auth === firstAccount.authorization) return { id: 'account-one' };
      if (auth === secondAccount.authorization) return { id: 'account-two' };
      throw Object.assign(new Error('unauthorized'), { status: 401 });
    },
    canonicalProjectId: async (person, id) => {
      if (person.id !== 'account-one' || ![projectId, 'alias'].includes(id)) {
        throw Object.assign(new Error('forbidden'), { status: 403 });
      }
      return projectId;
    },
    v2Store: {
      buildOverviewPayload: async () => ({ image: { url: assetPath } }),
      applyComicBalloonPatch: async (patch) => {
        writes.push(patch.projectId);
        return { projectId: patch.projectId };
      },
      readAsset: async (id, assetId) => id === projectId && assetId === 'still.png'
        ? { bytes: Buffer.from('private fixture'), contentType: 'image/png' }
        : null,
    },
  }));
  const server = app.listen(0, '127.0.0.1');
  t.after(() => new Promise((resolve) => server.close(resolve)));
  await once(server, 'listening');
  const request = (route, init) => fetch('http://127.0.0.1:' + server.address().port + route, init);
  assert.equal((await request(assetPath)).status, 401);
  assert.equal((await request(assetPath, { headers: secondAccount })).status, 403);
  assert.equal((await request(projectPath + '/overview', { headers: secondAccount })).status, 403);
  const patch = (headers) => request('/studio-api/v2/media/comic-balloon-patch', {
    method: 'POST',
    headers: { ...headers, 'content-type': 'application/json' },
    body: JSON.stringify({ projectId: 'alias' }),
  });
  assert.equal((await patch(secondAccount)).status, 403);
  assert.equal((await patch(firstAccount)).status, 200);
  assert.deepEqual(writes, [projectId]);

  const overview = await request(projectPath + '/overview', { headers: firstAccount });
  assert.equal(overview.status, 200);
  assert.equal(overview.headers.get('cache-control'), 'private, no-store');
  const { image } = await overview.json();
  assert.equal(await (await request(image.url)).text(), 'private fixture');
  clock += 301000;
  assert.equal((await request(image.url)).status, 401);
});

test('Studio has no device-vault fallback for hosted credentials', async (t) => {
  const dataDir = await mkdtemp(path.join(os.tmpdir(), 'morpheus-studio-test-'));
  t.after(() => rm(dataDir, { recursive: true, force: true }));
  const store = createV2CompositionStore({ dataDir, env: {} });
  await assert.rejects(store.listConnections('fixture-owner'), { message: 'persistent_vault_unavailable' });
  await assert.rejects(
    store.setConnection('fixture-owner', { provider: 'higgsfield_api_key', secret: 'synthetic-test-value' }),
    { message: 'vault_key_unavailable' },
  );
});

test('an empty project has no measured media review and spatial capture is unavailable without evidence', async (t) => {
  const dataDir = await mkdtemp(path.join(os.tmpdir(), 'morpheus-studio-test-'));
  t.after(() => rm(dataDir, { recursive: true, force: true }));
  const store = createV2CompositionStore({ dataDir, env: {}, localVault: true });
  const project = await store.createProject('Synthetic review');
  const delivery = await store.buildDeliveryScorecard(project.project_id);
  assert.equal(delivery.scorecard.measured_review_status, 'not_run');
  assert.equal(delivery.scorecard.quality_score, null);
  assert.equal(delivery.scorecard.accuracy_score, null);
  assert.deepEqual(delivery.deliverables, []);
  const check = await store.checkSpatialScene(project.project_id, {
    renderedProbe: { hasEvidence: true, deadFrames: 0, frameCount: 16 },
  });
  assert.equal(check.passed, false);
  assert.equal(check.rendered.status, 'not_run');
  assert.equal(check.ownerUnavailable, true);
  const reloaded = await store.loadProject(project.project_id);
  assert.equal(reloaded.spatial.revision, 0);
  assert.equal(reloaded.spatial.scene_graph, null);
  assert.equal(reloaded.spatial.checkReport, null);
  await assert.rejects(store.patchSpatialScene(project.project_id, {}), { message: 'spatial_owner_unavailable' });
});
