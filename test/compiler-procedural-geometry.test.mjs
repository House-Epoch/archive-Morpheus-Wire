import assert from 'node:assert/strict';
import test from 'node:test';

import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import { primitiveBounds } from '../src/spatial/measurement.mjs';

const HEADER = 'W seed=37 u=m tod=day';
const registry = await loadRegistry();

function compile(...lines) {
  return compileSpatialLang([HEADER, ...lines].join('\n'), registry);
}

function entityParts(result, id) {
  return result.scene.primitives.filter(({ entityId }) => entityId === id);
}

function aggregateBounds(primitives) {
  const measured = primitives.map(primitiveBounds);
  return {
    min: [0, 1, 2].map((axis) => Math.min(...measured.map(({ min }) => min[axis]))),
    max: [0, 1, 2].map((axis) => Math.max(...measured.map(({ max }) => max[axis]))),
  };
}

test('explicit nonprimitive objects compile as recognizable shared-root prototypes', () => {
  const result = compile(
    'P ch chair @0,0,0 label="Reading Chair"',
    'P cr car @5,0,0 label="Blue Car"',
    'P tr tree @10,0,0 label="Shade Tree"',
  );

  assert.deepEqual(result.scene.labels.map(({ id }) => id), ['chair', 'car', 'tree']);
  assert.deepEqual(entityParts(result, 'chair').map(({ id }) => id), ['chair:seat', 'chair:base', 'chair:back']);
  assert.equal(entityParts(result, 'car').filter(({ partRole }) => partRole === 'tire').length, 4);
  assert.deepEqual(entityParts(result, 'tree').map(({ id }) => id), ['tree:trunk', 'tree:crown']);
  for (const id of ['chair', 'car', 'tree']) {
    const parts = entityParts(result, id);
    assert.ok(parts.length > 1);
    assert.ok(parts.every((part) => part.entityId === id));
  }
  assert.ok(entityParts(result, 'tree').find(({ id }) => id.endsWith(':trunk')).segments > 4);
});

test('cast people use a grounded multi-part humanoid envelope', () => {
  const result = compile('C ava @0,0,0 label="Ava"');
  const parts = entityParts(result, 'ava');
  assert.deepEqual(parts.map(({ id }) => id), ['ava:leg-l', 'ava:leg-r', 'ava:torso', 'ava:head']);
  const bounds = aggregateBounds(parts);
  assert.ok(Math.abs(bounds.min[1]) < 1e-7);
  assert.ok(Math.abs(bounds.max[1] - 1.9) < 1e-7);
  assert.equal(result.scene.labels.filter(({ id }) => id === 'ava').length, 1);
});

test('counted fences become one numbered semantic assembly with continuous parts', () => {
  const result = compile('P fn perimeter @0,0,0 n=4 label="Perimeter Fence"');
  const parts = entityParts(result, 'perimeter');
  assert.equal(result.scene.labels.filter(({ id }) => id === 'perimeter').length, 1);
  assert.equal(result.scene.labels.some(({ id }) => id.startsWith('perimeter.')), false);
  assert.equal(parts.filter(({ partRole }) => partRole === 'fence-post').length, 5);
  assert.equal(parts.filter(({ partRole }) => partRole === 'fence-rail').length, 8);
  assert.ok(parts.every(({ id, entityId, fenceAssembly }) => id.startsWith('perimeter.') && entityId === 'perimeter' && fenceAssembly));
  assert.deepEqual(result.scene.anchorPositions.perimeter, [0, 0, 0]);
});

test('closed spline fences preserve authored turns under one label and root', () => {
  const result = compile(
    'P fn courtyard ~(@-2,0,-2 @2,0,-2 @2,0,2 @-2,0,2 @-2,0,-2) label="Courtyard Fence"',
  );
  const parts = entityParts(result, 'courtyard');
  assert.equal(result.scene.labels.filter(({ id }) => id === 'courtyard').length, 1);
  assert.equal(parts.filter(({ partRole }) => partRole === 'fence-post').length, 8);
  assert.equal(parts.filter(({ partRole }) => partRole === 'fence-rail').length, 16);
  assert.ok(parts.every(({ entityId }) => entityId === 'courtyard'));
  const first = parts.find(({ id }) => id === 'courtyard.post001');
  assert.deepEqual(first.position, [-2, 0.6, -2]);
});

test('building prototypes retain room targeting metadata and shell presentation', () => {
  const result = compile('R hs(rm=1) home *');
  const walls = result.scene.primitives.filter(({ role }) => role === 'wall');
  assert.ok(walls.length > 4);
  assert.ok(walls.every(({ roomId, wallSide, parentId }) => roomId === 'home.rm' && wallSide && parentId));

  const shell = result.scene.primitives.filter(({ entityId }) => entityId === 'home');
  assert.equal(shell.length, 1);
  assert.equal(shell[0].role, 'shell');
  assert.equal(shell[0].opacity, 0.22);
  assert.equal(shell[0].wireframe, true);
});

test('prototype parts use a decoupled capacity while resource budgets remain authoritative', () => {
  const source = [
    HEADER,
    ...Array.from({ length: 45 }, (_, index) => 'R hs(rm=6) h' + (index + 1) + ' *'),
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  assert.ok(result.scene.stats.entities < 12000);
  assert.ok(result.scene.stats.primitives > 12000);
  assert.ok(result.scene.stats.primitives < 48000);
  assert.equal(result.resourcePlan.ok, true);
});
