import test from 'node:test';
import assert from 'node:assert/strict';

import { instantiateVehicleAnchors, planVehicleAssembly } from '../src/pcg/vehicles.mjs';
import { attachToParent, composeTransform, findDottedParent, translateHierarchy } from '../src/world/parenting.mjs';

test('small vehicle sockets are stable immutable addressable children', () => {
  const anchors = instantiateVehicleAnchors({
    code: 'cr',
    parentId: 'cr1',
    parentPosition: [10, 0, 5],
    parentRotation: [90, 0, 0],
  });
  assert.deepEqual(anchors.map((anchor) => anchor.id), ['cr1.st1', 'cr1.st2', 'cr1.st3', 'cr1.st4']);
  assert.ok(anchors.every((anchor) => anchor.immutable && anchor.affordances.includes('SIT')));
  assert.notDeepEqual(anchors[0].position, [9.35, 0.45, 5.45], 'parent yaw must compose into world position');
});

test('stripped small vehicles express missing seats through a variant, not socket deltas', () => {
  const anchors = instantiateVehicleAnchors({
    code: 'cr',
    variant: 'stripped',
    parentId: 'cr1',
    parentPosition: [0, 0, 0],
  });
  assert.deepEqual(anchors.map((anchor) => anchor.id), ['cr1.st1']);
  assert.equal(anchors[0].variant, 'stripped');
  assert.equal(anchors[0].immutable, true);
});

test('large vehicle solve is deterministic and keeps a shell identity', () => {
  const input = { code: 'bus', ruleId: 'bs1', args: { rows: 12, seats: 4 }, seed: 91 };
  const a = planVehicleAssembly(input);
  const b = planVehicleAssembly(input);
  assert.deepEqual(a, b);
  assert.equal(a.shell.id, 'bs1');
  assert.equal(a.shell.dualIdentity, true);
  assert.equal(a.anchors.length, 48);
  assert.ok(a.anchors.every((anchor) => anchor.parentId === 'bs1' && anchor.immutable));
  assert.equal(a.rulePackVersion, '1.0.0');
});

test('dotted parent and on-parent attachment preserve a movable hierarchy', () => {
  const parent = { id: 'cr1', position: [0, 0, 0], rotation: [0, 0, 0], deleted: false };
  const seat = { id: 'cr1.st2', parentId: 'cr1', position: [0.5, 0.5, 0], rotation: [0, 0, 0], deleted: false };
  const actor = { id: 'beth', position: [0.5, 0.5, 0], rotation: [0, 0, 0], deleted: false };
  const entities = new Map([[parent.id, parent], [seat.id, seat], [actor.id, actor]]);
  assert.equal(findDottedParent('cr1.st2', entities), 'cr1');
  attachToParent(actor, seat);
  const moved = [];
  translateHierarchy('cr1', [40, 0, 10], entities, (entity, position) => {
    entity.position = position;
    moved.push(entity.id);
  });
  assert.deepEqual(moved, ['cr1', 'cr1.st2', 'beth']);
  assert.deepEqual(actor.position, [40.5, 0.5, 10]);
});

test('composeTransform applies parent position and yaw', () => {
  const transformed = composeTransform({ position: [10, 2, 20], rotation: [90, 0, 0] }, [2, 1, 0]);
  assert.ok(Math.abs(transformed.position[0] - 10) < 1e-9);
  assert.deepEqual(transformed.position.map((n) => Math.round(n)), [10, 3, 18]);
});
