import assert from 'node:assert/strict';
import test from 'node:test';

import { loadRegistry } from '../src/registry.mjs';
import {
  ACTOR_LOCAL_FORWARD_AXIS,
  MESH_PROTOTYPE_COVERAGE,
  MESH_PROTOTYPE_PROFILES,
  auditMeshPrototypeCoverage,
  buildGroundedHumanoidPrototype,
  buildMeshPrototype,
  prototypeBounds,
  tintPrototypeColor,
} from '../src/render/mesh-prototypes.mjs';

const registry = await loadRegistry();

test('procedural profiles exactly cover every non-primitive registry entry', () => {
  const audit = auditMeshPrototypeCoverage(registry.entries);
  assert.equal(audit.passed, true, JSON.stringify(audit, null, 2));
  assert.deepEqual(audit.missingIds, []);
  assert.deepEqual(audit.unexpectedIds, []);
  assert.deepEqual(audit.profileMismatches, []);
  assert.equal(MESH_PROTOTYPE_COVERAGE.profileCount, registry.entries.filter(({ kind }) => kind !== 'primitive').length);
  assert.ok(MESH_PROTOTYPE_COVERAGE.familyCount >= 30);
});

test('no static mesh or prop silently falls back to one opaque box', () => {
  const audit = auditMeshPrototypeCoverage(registry.entries);
  assert.deepEqual(audit.singleOpaqueBoxIds, []);
  for (const entry of registry.entries.filter(({ kind }) => kind === 'static_mesh' || kind === 'prop')) {
    const prototype = buildMeshPrototype(entry);
    assert.equal(prototype.fallback, false, entry.id);
    assert.ok(prototype.parts.length >= 2, entry.id);
    assert.ok(new Set(prototype.parts.map(({ id }) => id)).size === prototype.parts.length, entry.id);
  }
});

test('every prototype preserves its exact registry meter envelope and remains grounded', () => {
  for (const entry of registry.entries.filter(({ kind }) => kind !== 'primitive')) {
    const prototype = buildMeshPrototype(entry);
    const bounds = prototypeBounds(prototype.parts);
    const [w, h, d] = entry.preview.size;
    const expectedMin = [-w / 2, 0, -d / 2];
    const expectedMax = [w / 2, h, d / 2];
    expectedMin.forEach((value, axis) => assert.ok(Math.abs(bounds.min[axis] - value) < 1e-7, entry.id + ':min:' + axis));
    expectedMax.forEach((value, axis) => assert.ok(Math.abs(bounds.max[axis] - value) < 1e-7, entry.id + ':max:' + axis));
    assert.ok(prototype.parts.length <= 8, entry.id + ' exceeds low-poly part budget');
    assert.equal(new Set(prototype.parts.map(({ id }) => id)).size, prototype.parts.length, entry.id + ':duplicate-part-id');
  }
});

test('high-value semantic families expose recognizable part structure', () => {
  const chair = buildMeshPrototype('mesh.furniture.chair');
  assert.deepEqual(chair.parts.map(({ id }) => id), ['seat', 'base', 'back']);

  const window = buildMeshPrototype('mesh.architecture.window');
  assert.ok(window.parts.some(({ materialRole, opacity }) => materialRole === 'glass' && opacity < 0.5));

  const car = buildMeshPrototype('mesh.vehicle.car');
  assert.equal(car.parts.filter(({ id }) => id.startsWith('wheel-')).length, 4);

  const tree = buildMeshPrototype('mesh.vegetation.tree');
  assert.deepEqual(tree.parts.map(({ id }) => id), ['trunk', 'crown']);

  const person = buildMeshPrototype('mesh.actor.mannequin_prop');
  assert.ok(person.parts.some(({ id }) => id === 'head'));
  assert.ok(person.parts.filter(({ id }) => id.startsWith('leg-')).length === 2);

  const actor = buildGroundedHumanoidPrototype([0.6, 1.8, 0.4], { semanticId: 'actor.person.extra' });
  const expectedActorBounds = { min: [-0.3, 0, -0.2], max: [0.3, 1.8, 0.2], size: [0.6, 1.8, 0.4] };
  for (const key of ['min', 'max', 'size']) {
    expectedActorBounds[key].forEach((value, axis) => assert.ok(Math.abs(actor.bounds[key][axis] - value) < 1e-7));
  }
  assert.equal(actor.semanticId, 'actor.person.extra');

  const named = buildGroundedHumanoidPrototype([0.6, 1.9, 0.4], {
    semanticId: 'actor.person.key_cast',
    fidelity: 'key-cast',
  });
  assert.equal(named.fidelity, 'key-cast');
  assert.deepEqual(named.localForwardAxis, ACTOR_LOCAL_FORWARD_AXIS);
  assert.equal(named.parts.length, 20);
  assert.ok(named.parts.some(({ id, rotation }) => id === 'nose' && rotation[1] === 90));
  assert.ok(named.parts.filter(({ id }) => id.startsWith('eye-')).length === 2);
  assert.ok(named.parts.filter(({ id }) => id.startsWith('foot-')).every(({ localPosition }) => localPosition[2] > 0));
});

test('frames and stairs follow the longer horizontal envelope axis', () => {
  const eastWestDoor = buildMeshPrototype('mesh.architecture.door', { size: [0.15, 2.1, 1] });
  const doorSides = eastWestDoor.parts.filter(({ id }) => id === 'frame-l' || id === 'frame-r');
  assert.ok(doorSides.every(({ size }) => size[2] < size[0]));
  assert.ok(doorSides.every(({ localPosition }) => localPosition[2] !== 0));

  const stair = buildMeshPrototype('module.building.stair', { size: [2.5, 3, 1.2] });
  assert.ok(stair.parts.every(({ size }) => size[0] < size[2]));
  assert.ok(stair.parts.some(({ localPosition }) => localPosition[0] !== 0));
  assert.ok(stair.parts.every(({ localPosition }) => localPosition[2] === 0));
  assert.deepEqual(stair.bounds.min, [-1.25, 0, -0.6]);
  assert.deepEqual(stair.bounds.max, [1.25, 3, 0.6]);
});

test('prototype sizing is parametric and missing semantics fail closed', () => {
  const scaled = buildMeshPrototype('mesh.furniture.sofa', { size: [3, 1.2, 1.1] });
  assert.deepEqual(scaled.bounds.min, [-1.5, 0, -0.55]);
  assert.deepEqual(scaled.bounds.max, [1.5, 1.2, 0.55]);
  assert.throws(() => buildMeshPrototype('mesh.unknown.future'), (error) => error.code === 'MESH_PROTOTYPE_MISSING');
  assert.equal(MESH_PROTOTYPE_PROFILES['mesh.vehicle.car'].variant, 'car');
});

test('log prototypes preserve nonuniform vertical envelopes', () => {
  const tall = buildMeshPrototype('mesh.terrain.log', { size: [0.5, 1, 2.4] });
  assert.deepEqual(tall.bounds.min, [-0.25, 0, -1.2]);
  assert.deepEqual(tall.bounds.max, [0.25, 1, 1.2]);
  const alongX = buildMeshPrototype('mesh.terrain.log', { size: [2.4, 0.8, 0.4] });
  assert.deepEqual(alongX.bounds.min, [-1.2, 0, -0.2]);
  assert.deepEqual(alongX.bounds.max, [1.2, 0.8, 0.2]);
});

test('prototype color tinting is deterministic and bounded', () => {
  assert.equal(tintPrototypeColor('#808080', 1.25), '#a0a0a0');
  assert.equal(tintPrototypeColor('#f0f0f0', 2), '#ffffff');
  assert.equal(tintPrototypeColor('not-a-color', 0.5), 'not-a-color');
});
