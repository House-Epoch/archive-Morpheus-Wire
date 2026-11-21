import test from 'node:test';
import assert from 'node:assert/strict';
import { REQUIRED_SPATIAL_CHECKS, currentSpatialProbe, projectSpatialCheck, createSpatialRuntimePort } from '../studio/spatial-evidence.mjs';

const wire = () => ({ contract: 'spatial.check_report/1', reportId: 'report', sceneRevision: 2, policyVersion: 'observed-frame-fixture',
  completedStages: ['static', 'sampled_state', 'rendered'],
  checks: REQUIRED_SPATIAL_CHECKS.map((checkId) => ({ checkId, stage: checkId.split('.')[0], result: 'passed' })) });
const summary = () => ({ ok: true, rendered: { hasEvidence: true, deadFrames: 0, frameCount: 24 },
  diagnostics: { coverage: { renderedFullRate: true, notRunCount: 0 } } });
const provenance = () => ({ contentDigest: 'digest', sceneRevision: 2, storyRevision: 3, captureId: 'capture', planDigest: 'plan',
  receipt: { terminalStatus: 'complete', planDigest: 'plan' }, registrationStatus: 'registered' });
const state = () => ({ revision: 2, duration_seconds: 1, captureProvenance: provenance() });
const probe = () => ({ revision: 2, storyRevision: 3, contentDigest: 'digest', captureId: 'capture', fps: 24,
  coveredInterval: { startT: 0, endT: 1 }, frames: Array.from({ length: 24 }, (_, index) => ({ t: index / 24 })) });

test('display projection preserves exact shared wire report and individual unavailable coverage', () => {
  const raw = wire();
  raw.checks.at(-1).result = 'not_run';
  const details = summary(); details.diagnostics.coverage.renderedFullRate = false;
  const view = JSON.parse(JSON.stringify(projectSpatialCheck(raw, details, { revision: 2, authored: true, provenance: provenance() })));
  assert.deepEqual(view.wireReport, raw);
  assert.equal(view.contract, undefined, 'view does not invent another wire namespace');
  assert.equal(view.checks.at(-1).result, 'not_run');
  assert.equal(view.rendered.status, 'not_run');
  assert.equal(view.passed, false);
});

test('qualification requires authored blocking, registered artifacts, and complete checks', () => {
  assert.equal(projectSpatialCheck(wire(), summary(), { authored: true, provenance: provenance() }).passed, true);
  assert.equal(projectSpatialCheck(wire(), summary(), { authored: false, provenance: provenance() }).passed, false);
  assert.equal(projectSpatialCheck(wire(), summary(), { authored: true, provenance: { ...provenance(), registrationStatus: 'diagnostic_local_only' } }).passed, false);
});

test('zero-dead-frame display does not turn an unrun motion check into a pass', () => {
  const raw = wire(); raw.checks.find((row) => row.checkId === 'rendered.dead_frames').result = 'not_run';
  assert.equal(projectSpatialCheck(raw, summary(), { authored: true, provenance: provenance() }).rendered.zeroDeadFrames, false);
});

test('cached evidence binds digest, scene and story revisions, capture receipt and complete time coverage', () => {
  const spatial = state(); const good = probe();
  assert.equal(currentSpatialProbe(spatial, 3, { contentDigest: 'digest' }, good), good);
  for (const altered of [ { ...good, revision: 1 }, { ...good, storyRevision: 2 }, { ...good, contentDigest: 'old' },
    { ...good, captureId: 'other' }, { ...good, frames: good.frames.slice(0, 12) },
    { ...good, coveredInterval: { startT: 0, endT: 0.5 } }, { ...good, frames: good.frames.filter((_, index) => index !== 5) } ]) {
    assert.equal(currentSpatialProbe(spatial, 3, { contentDigest: 'digest' }, altered), null);
  }
  assert.equal(currentSpatialProbe({ ...spatial, captureProvenance: null }, 3, { contentDigest: 'digest' }, good), null);
});

test('runtime capture adapter requires host context and never promotes payload authority', async () => {
  let observed;
  const port = createSpatialRuntimePort({ renderSpatialCaptures: async (...args) => {
    observed = args; return { blockingStill: { assetId: 'still' }, previsVideo: { assetId: 'video' } };
  } });
  await assert.rejects(() => port.renderCapture({ projectId: 'project', payload: { ownerContext: { ownerAuthId: 'forged' } } }), /spatial_owner_context_required/);
  const context = { ownerAuthId: 'authenticated', expectedEpoch: 4 };
  const result = await port.renderCapture({ projectId: 'project', ownerContext: context });
  assert.equal(observed[1].ownerContext, context);
  assert.equal(observed[2], 'authenticated');
  assert.equal(result.blockingStills[0].assetId, 'still');
});
