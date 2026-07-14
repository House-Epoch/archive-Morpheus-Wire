import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang, PIPELINE_STAGES, stageIds } from '../src/mtl/compiler.mjs';
import { runPipeline } from '../src/mtl/pipeline.mjs';
import { loadRegistry } from '../src/registry.mjs';
import {
  applyDegradationLevel,
  degradationSteps,
  isProtectedEntity,
  recommendDegradationLevel,
} from '../src/profile/runtime-policy.mjs';
import { loadExecutionProfile } from '../src/profile/resource-planner.mjs';

const HEADER = 'W seed=9 u=m tod=day';
const registry = await loadRegistry();

test('pipeline stage contracts are complete and ordered', () => {
  const ids = stageIds();
  assert.deepEqual(ids, ['decode', 'parse', 'expand', 'timeline', 'cameras', 'queries', 'resources', 'emit']);
  assert.equal(PIPELINE_STAGES.length, 8);
  for (const stage of PIPELINE_STAGES) {
    assert.ok(stage.id && stage.input && stage.output && stage.description);
  }
});

test('runPipeline mutates context in stage order', () => {
  const order = [];
  const ctx = runPipeline(
    [
      { id: 'a', run: (c) => { order.push('a'); c.a = 1; } },
      { id: 'b', run: (c) => { order.push('b'); c.b = c.a + 1; } },
    ],
    {},
    { trace: true },
  );
  assert.deepEqual(order, ['a', 'b']);
  assert.equal(ctx.b, 2);
  assert.equal(ctx.pipelineTrace.length, 2);
});

test('compileSpatialLang reports pipeline stages in order', () => {
  const result = compileSpatialLang([HEADER, 'P ch c1 @0,0,0 label="Chair"'].join('\n'), registry);
  assert.ok(Array.isArray(result.pipelineStages));
  assert.deepEqual(result.pipelineStages, [
    'decode',
    'parse',
    'expand',
    'timeline',
    'cameras',
    'queries',
    'resources',
    'emit',
  ]);
  assert.ok(result.diagnostics.some((d) => d.code === 'MCG-PIPELINE'));
  assert.deepEqual(result.validation.pipelineStages, result.pipelineStages);
});

test('primitives carry role for runtime degradation', () => {
  const result = compileSpatialLang([HEADER, 'R bld(rm=1) *'].join('\n'), registry);
  const wall = result.scene.primitives.find((p) => p.role === 'wall');
  const door = result.scene.primitives.find((p) => p.role === 'door');
  const room = result.scene.primitives.find((p) => p.role === 'room');
  assert.ok(wall && door && room);
});

test('isProtectedEntity guards people, doors, stairs, rooms', () => {
  assert.equal(isProtectedEntity({ kind: 'person' }), true);
  assert.equal(isProtectedEntity({ role: 'door' }), true);
  assert.equal(isProtectedEntity({ role: 'stair' }), true);
  assert.equal(isProtectedEntity({ role: 'room' }), true);
  assert.equal(isProtectedEntity({ role: 'window' }), false);
  assert.equal(isProtectedEntity({ role: 'furnishing' }), false);
});

test('applyDegradationLevel drops cosmetics before protected classes', () => {
  const instances = [
    { id: 'a', role: 'window', kind: 'object' },
    { id: 'b', role: 'wall', kind: 'object' },
    { id: 'c', role: 'door', kind: 'object' },
    { id: 'd', kind: 'person' },
    { id: 'e', role: 'furnishing', kind: 'object' },
    { id: 'f', role: 'district-fill', lod: 'far', kind: 'object' },
  ];
  const L1 = applyDegradationLevel(instances, 1);
  assert.equal(L1.find((i) => i.id === 'a').visible, false);
  assert.equal(L1.find((i) => i.id === 'e').visible, false);
  assert.equal(L1.find((i) => i.id === 'f').visible, false, 'far LOD drops before authored structure');
  assert.equal(L1.find((i) => i.id === 'c').visible, true);
  assert.equal(L1.find((i) => i.id === 'd').visible, true);

  const L2 = applyDegradationLevel(instances, 2);
  assert.equal(L2.find((i) => i.id === 'b').visible, false);
  assert.equal(L2.find((i) => i.id === 'c').visible, true);
});

test('recommendDegradationLevel scales with estimate pressure', () => {
  const budgets = loadExecutionProfile().budgets;
  assert.equal(recommendDegradationLevel({ residentTriangles: 1000, drawCallsPerFrame: 10 }, budgets), 0);
  assert.ok(
    recommendDegradationLevel(
      { residentTriangles: budgets.residentTriangles * 0.9, drawCallsPerFrame: 10 },
      budgets,
    ) >= 1,
  );
  assert.ok(
    recommendDegradationLevel(
      { residentTriangles: budgets.residentTriangles + 1, drawCallsPerFrame: budgets.drawCallsPerFrame + 1 },
      budgets,
    ) >= 3,
  );
});

test('degradationSteps includes fail terminal', () => {
  const steps = degradationSteps();
  assert.ok(steps.includes('instance-identical-meshes'));
  assert.ok(steps.includes('fail'));
});
