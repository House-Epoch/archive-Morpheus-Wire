import test from 'node:test';
import assert from 'node:assert/strict';

import { buildSceneIr, validateSceneIrShape } from '../src/ir/emit.mjs';
import { buildStoryboard } from '../src/render/softpng.mjs';
import {
  baseCenterFromPrimitive,
  internalSizeToWire,
  primitiveBounds,
  primitiveCenterFromBase,
  sceneMeasurementMetadata,
  summarizePrimitiveBounds,
  validateSceneMeasurements,
  wireSizeToInternal,
} from '../src/spatial/measurement.mjs';
import { queryVis } from '../src/spatial/queries.mjs';

function assertVectorClose(actual, expected, epsilon = 1e-10) {
  assert.equal(actual.length, expected.length);
  actual.forEach((value, index) => {
    assert.ok(
      Math.abs(value - expected[index]) <= epsilon,
      `axis ${index}: expected ${expected[index]}, got ${value}`,
    );
  });
}

function box(overrides = {}) {
  return {
    id: 'box',
    entityId: 'box',
    shape: 'box',
    size: [1, 1, 1],
    position: [0, 0.5, 0],
    rotation: [0, 0, 0],
    scale: [1, 1, 1],
    opacity: 1,
    wireframe: false,
    visible: true,
    ...overrides,
  };
}

test('wire size, internal size, base anchor, and world bounds have one exact meter contract', () => {
  const wireSize = [4, 5, 6]; // width, depth, height
  const internalSize = wireSizeToInternal(wireSize);
  assert.deepEqual(internalSize, [4, 6, 5]);
  assert.deepEqual(internalSizeToWire(internalSize), wireSize);

  const base = [1, 2, 3];
  const center = primitiveCenterFromBase(base, internalSize);
  assert.deepEqual(center, [1, 5, 3]);
  assert.deepEqual(baseCenterFromPrimitive(center, internalSize), base);

  const bounds = primitiveBounds(box({ size: internalSize, position: center }));
  assert.deepEqual(bounds.min, [-1, 2, 0.5]);
  assert.deepEqual(bounds.max, [3, 8, 5.5]);
  assert.deepEqual(bounds.size, internalSize);
  assert.equal(bounds.units, 'm');
});

test('rotation-aware bounds match yaw, pitch, roll order and authoritative full size', () => {
  const yawed = primitiveBounds(
    box({ size: [10, 2, 4], position: [1, 2, 3], rotation: [90, 0, 0] }),
  );
  assertVectorClose(yawed.min, [-1, 1, -2]);
  assertVectorClose(yawed.max, [3, 3, 8]);
  assertVectorClose(yawed.size, [4, 2, 10]);

  const pitched = primitiveBounds(
    box({ size: [2, 4, 6], position: [0, 0, 0], rotation: [0, 90, 0], scale: [2, 1, 0.5] }),
  );
  // Full size is already the final meter envelope, so legacy scale is not double-applied.
  assertVectorClose(pitched.size, [2, 6, 4]);

  const rolled = primitiveBounds(
    box({ size: [2, 6, 4], position: [0, 0, 0], rotation: [0, 0, 90] }),
  );
  assertVectorClose(rolled.size, [6, 2, 4]);

  const legacyScaledSphere = primitiveBounds({
    id: 'legacy-sphere',
    shape: 'sphere',
    radius: 1,
    position: [0, 0, 0],
    rotation: [0, 0, 0],
    scale: [2, 3, 4],
  });
  assertVectorClose(legacyScaledSphere.size, [4, 6, 8]);

  // Legacy cylinder: scale multiplies radius/height envelope when size is absent.
  const legacyScaledCylinder = primitiveBounds({
    id: 'legacy-cylinder',
    shape: 'cylinder',
    radius: 0.5,
    height: 2,
    position: [0, 0, 0],
    rotation: [0, 0, 0],
    scale: [2, 1.5, 3],
  });
  assertVectorClose(legacyScaledCylinder.size, [2, 3, 3]);
});

test('explicit full size is authoritative for non-uniform round primitive bounds', () => {
  const hill = primitiveBounds({
    id: 'hill',
    shape: 'sphere',
    radius: 4,
    size: [8, 3, 8],
    position: [0, 1.5, 0],
    rotation: [0, 0, 0],
    scale: [1, 1, 1],
  });
  assert.deepEqual(hill.min, [-4, 0, -4]);
  assert.deepEqual(hill.max, [4, 3, 4]);
  assert.deepEqual(hill.size, [8, 3, 8]);
});

test('Scene IR emits and validates explicit meter, axis, and anchor metadata', () => {
  const primitive = box({ size: [4, 6, 5], position: [1, 5, 3] });
  const scene = buildSceneIr({ primitives: [primitive], anchorPositions: { box: [1, 2, 3] } });
  assert.deepEqual(
    {
      units: scene.units,
      metersPerUnit: scene.metersPerUnit,
      positionAxisOrder: scene.positionAxisOrder,
      sizeAxisOrder: scene.sizeAxisOrder,
      wireSizeAxisOrder: scene.wireSizeAxisOrder,
      entityPositionAnchor: scene.entityPositionAnchor,
      primitivePositionAnchor: scene.primitivePositionAnchor,
    },
    sceneMeasurementMetadata(),
  );
  assert.deepEqual(validateSceneMeasurements(scene), { ok: true, issues: [] });
  assert.deepEqual(validateSceneIrShape(scene), { ok: true, issues: [] });
});

test('measurement validation identifies unit, non-finite anchor, and non-positive size faults', () => {
  const scene = buildSceneIr({
    primitives: [box()],
    anchorPositions: { box: [0, 0, 0] },
  });
  scene.metersPerUnit = 0.01;
  scene.primitives[0].size = [1, 0, 1];
  scene.anchorPositions.box = [Number.NaN, 0, 0];

  const result = validateSceneMeasurements(scene);
  assert.equal(result.ok, false);
  assert.ok(result.issues.includes('metersPerUnit'));
  assert.ok(result.issues.includes('primitives[0].size'));
  assert.ok(result.issues.includes('anchorPositions.box'));
  assert.equal(validateSceneIrShape(scene).ok, false);
});

test('bounds summary is in meters and includes rotated visible primitives only', () => {
  const summary = summarizePrimitiveBounds([
    box({ id: 'long', size: [10, 2, 4], position: [0, 1, 0], rotation: [90, 0, 0] }),
    box({ id: 'hidden', size: [100, 100, 100], visible: false }),
  ]);
  assert.equal(summary.units, 'm');
  assert.equal(summary.metersPerUnit, 1);
  assert.equal(summary.primitiveCount, 1);
  assertVectorClose(summary.min, [-2, 0, -5]);
  assertVectorClose(summary.max, [2, 2, 5]);
  assertVectorClose(summary.size, [4, 2, 10]);
  assert.ok(summary.diagonalM > 10);
});

test('visibility eye height is relative to each entity base anchor', () => {
  const left = { id: 'left', position: [-3, 10, 0] };
  const right = { id: 'right', position: [3, 10, 0] };
  const groundWall = box({
    id: 'ground-wall',
    entityId: 'ground-wall',
    size: [0.2, 3, 4],
    position: [0, 1.5, 0],
  });
  const upperWall = box({
    id: 'upper-wall',
    entityId: 'upper-wall',
    size: [0.2, 3, 4],
    position: [0, 11.5, 0],
  });

  const clear = queryVis(left, right, [groundWall]);
  assert.equal(clear.visible, true);
  assert.deepEqual(clear.eyePositionsM.left, [-3, 11.55, 0]);
  assert.deepEqual(clear.eyePositionsM.right, [3, 11.55, 0]);

  const blocked = queryVis(left, right, [upperWall]);
  assert.equal(blocked.visible, false);
  assert.equal(blocked.blocker, 'upper-wall');
});

test('soft storyboard reports shared bounds and scales its fallback shot to the scene', () => {
  const primitive = box({ size: [100, 10, 20], position: [20, 5, -10] });
  const scene = buildSceneIr({ primitives: [primitive], anchorPositions: { box: [20, 0, -10] } });
  const board = buildStoryboard(scene, { width: 96, height: 54 });

  assert.equal(board.frameCount, 1);
  assert.deepEqual(board.measurement.bounds.center, [20, 5, -10]);
  assert.deepEqual(board.measurement.bounds.size, [100, 10, 20]);
  assert.deepEqual(board.frames[0].look, [20, 5, -10]);
  assert.ok(board.frames[0].eye[0] - board.frames[0].look[0] > 50);
});
