import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import {
  buildSpatialIndex,
  querySegmentCandidates,
  queryVis,
  queryClr,
} from '../src/spatial/queries.mjs';
import { planPath, sampleSpline, polylineLength } from '../src/pcg/path.mjs';
import { planBuilding } from '../src/pcg/building.mjs';
import { planCity } from '../src/pcg/city.mjs';
import {
  PRECEDENCE_TABLE,
  assertPrecedenceTable,
  precedes,
  precedenceIds,
} from '../src/world/precedence.mjs';
import {
  packLabels,
  sortLabelsByPriority,
  assertSingleOverlayCanvas,
  LABEL_PRIORITY,
} from '../src/render/label-layout.mjs';
import {
  groupForInstancing,
  drawCallCount,
  createContextLifecycle,
  onContextLost,
  onContextRestored,
  disposeRuntime,
  shouldRenderFrame,
} from '../src/render/runtime-cert.mjs';
import { applyAdjoin } from '../src/world/structural.mjs';

const HEADER = 'W seed=55 u=m tod=day';
const registry = await loadRegistry();

test('spatial index indexes opaque proxies and matches full-scan vis', () => {
  const result = compileSpatialLang(
    [
      HEADER,
      'P ch left @-4,0,0 label="L"',
      'P ch right @4,0,0 label="R"',
      'P wl wall @0,0,0 s=0.2,2.5,4 label="Wall"',
      'Q vis(left,right)',
    ].join('\n'),
    registry,
  );
  assert.ok(result.scene.spatialIndex);
  assert.ok(result.scene.spatialIndex.cellCount >= 1);
  assert.ok(result.scene.stats.spatialIndexed >= 1);
  const vis = result.scene.queries.find((q) => q.query === 'vis');
  assert.equal(vis.result.visible, false);

  const index = buildSpatialIndex(result.scene.primitives);
  const left = { id: 'left', position: [-4, 0, 0] };
  const right = { id: 'right', position: [4, 0, 0] };
  const withIndex = queryVis(left, right, result.scene.primitives, { spatialIndex: index });
  const without = queryVis(left, right, result.scene.primitives, {});
  assert.equal(withIndex.visible, without.visible);
  assert.equal(withIndex.blocker, without.blocker);
  const cands = querySegmentCandidates(index, -4, 1.55, 0, 4, 1.55, 0, 1);
  assert.ok(cands.length >= 1);
  assert.ok(cands.length <= result.scene.primitives.length);
});

test('path spline samples Catmull-Rom and differs by anchor', () => {
  const controls = [
    [0, 0, 0],
    [10, 0, 0],
    [20, 0, 5],
    [30, 0, 0],
  ];
  const samples = sampleSpline(controls, 8);
  assert.ok(samples.length > controls.length);
  assert.ok(polylineLength(samples) > 20);
  const rd = planPath({ ruleId: 'path1', anchor: 'rd', seed: 1 });
  const geo = planPath({ ruleId: 'path1', anchor: 'geo', seed: 1 });
  assert.notDeepEqual(rd.pathPoints[0], geo.pathPoints[0]);
  assert.ok(rd.pathPoints.length >= 3);
  const curved = planPath({ ruleId: 'path2', anchor: 'rd', seed: 2, token: 'rd~curve' });
  assert.ok(curved.pathPoints.length > 5);
  const compiled = compileSpatialLang([HEADER, 'R path() anchor=rd', 'R path() anchor=geo'].join('\n'), registry);
  const paths = compiled.scene.primitives.filter((p) => p.pathPoints);
  assert.ok(paths.length >= 2);
  assert.notEqual(paths[0].anchor, paths[1].anchor);
});

test('bld solver emits shell walls doors halls stairs for multi-story', () => {
  const plan = planBuilding({
    ruleId: 'bld1',
    args: { rm: 4, kit: 1, liv: 1, bath: 'auto' },
    storiesAbove: 2,
    storiesBelow: 1,
    autofill: true,
    seed: 3,
  });
  const roles = {};
  for (const e of plan.entities) roles[e.role] = (roles[e.role] || 0) + 1;
  assert.ok(roles.shell >= 1 || plan.shell);
  assert.ok(roles.wall >= 4);
  assert.ok(roles.door >= 1);
  assert.ok(roles.stair >= 1);
  assert.ok(roles.hallway >= 1 || plan.rooms.length < 3);
  assert.ok(roles.furnishing >= 2);
  assert.equal(plan.storiesAbove, 2);
  assert.equal(plan.storiesBelow, 1);
});

test('city solver spanning graph + arterials', () => {
  const plan = planCity({
    ruleId: 'city1',
    args: { hs: 6, sy: 1, pz: 1, dn: 7 },
    seed: 9,
  });
  assert.equal(plan.reachable, true);
  assert.equal(plan.mstRoadCount, plan.modules.length - 1);
  assert.ok(plan.arterialCount >= 2);
  assert.ok(plan.entities.some((e) => e.role === 'road' && /Arterial/i.test(e.label)));
});

test('precedence table is strict and published order', () => {
  assertPrecedenceTable();
  assert.ok(precedes('explicit-placement', 'rule-expansion'));
  assert.ok(precedes('rule-expansion', 'structural-relations'));
  assert.ok(precedes('deltas', 'spatial-queries'));
  assert.deepEqual(precedenceIds().slice(0, 3), [
    'explicit-placement',
    'rule-expansion',
    'structural-relations',
  ]);
  // Structural adjoin is a real stage after placement
  const a = { id: 'a', position: [0, 0, 0], size: [2, 1, 2] };
  const b = { id: 'b', position: [10, 0, 0], size: [2, 1, 2] };
  applyAdjoin(a, b, []);
  assert.ok(Math.abs(b.position[0] - a.position[0]) < 6);
  assert.equal(PRECEDENCE_TABLE.length >= 7, true);
});

test('label priority packing uses single overlay canvas (no per-label DOM)', () => {
  const labels = [];
  for (let i = 0; i < 20; i += 1) {
    labels.push({
      id: 'o' + i,
      text: 'Object ' + i,
      priority: LABEL_PRIORITY.default,
      anchorX: 400 + (i % 5) * 4,
      anchorY: 200 + Math.floor(i / 5) * 4,
    });
  }
  labels.push({ id: 'hero', text: 'Hero', kind: 'person', priority: LABEL_PRIORITY.person, anchorX: 400, anchorY: 200 });
  const ordered = sortLabelsByPriority(labels);
  assert.equal(ordered[0].id, 'hero');
  const layout = packLabels(labels, { viewW: 640, viewH: 360, maxLabels: 32 });
  assertSingleOverlayCanvas(layout);
  assert.equal(layout.labelNodeCount, 1);
  assert.ok(layout.placed.some((p) => p.id === 'hero'));
  assert.ok(layout.placed.length + layout.overflow.length === labels.length);
});

test('runtime cert: instancing groups, context loss, dispose, hidden pause', () => {
  const prims = [
    { shape: 'box', size: [1, 1, 1], color: '#fff', opacity: 1, wireframe: false },
    { shape: 'box', size: [1, 1, 1], color: '#fff', opacity: 1, wireframe: false },
    { shape: 'box', size: [2, 1, 1], color: '#f00', opacity: 1, wireframe: false },
  ];
  const groups = groupForInstancing(prims);
  assert.equal(groups.length, 2);
  assert.equal(drawCallCount(prims), 2);
  assert.equal(groups.find((g) => g.count === 2).drawCall, 1);

  let life = createContextLifecycle();
  assert.equal(shouldRenderFrame({ hidden: false }), true);
  assert.equal(shouldRenderFrame({ hidden: true }), false);
  onContextLost(life);
  assert.equal(life.state, 'lost');
  assert.equal(shouldRenderFrame({ contextLost: true }), false);
  onContextRestored(life, { degradationLevel: 1 });
  assert.equal(life.state, 'ready');
  assert.equal(life.degradationLevel, 1);
  disposeRuntime(life);
  assert.equal(life.disposed, true);
  assert.equal(shouldRenderFrame({ disposed: true }), false);
});

test('compile still green for path+bld+city together', () => {
  const result = compileSpatialLang(
    [
      HEADER,
      'R bld(rm=2,kit=1)^2 *',
      'R city(hs=4,sy=1,pz=1,dn=6)',
      'R path() anchor=rd',
      'Q dist(bld1,city.hs1)',
    ].join('\n'),
    registry,
  );
  assert.ok(result.scene.spatialIndex.indexedCount >= 1);
  assert.ok(result.worldHash);
  assert.ok(result.scene.queries.some((q) => q.query === 'dist'));
});
