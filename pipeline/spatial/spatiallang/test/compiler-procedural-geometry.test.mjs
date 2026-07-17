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

test('default infrastructure markings remain legible without overriding authored materials', () => {
  const automatic = compile(
    'P rd avenue @0,0,0 s=8,0.08,24',
    'P lot parking @12,0,0 s=12,0.05,10',
  );
  const roadBase = entityParts(automatic, 'avenue').find(({ id }) => id.endsWith(':base'));
  const roadGuide = entityParts(automatic, 'avenue').find(({ id }) => id.endsWith(':guide'));
  const parkingStripes = entityParts(automatic, 'parking').filter(({ id }) => id.includes(':stripe-'));

  assert.equal(roadBase.color, '#3f4a54');
  assert.equal(roadGuide.color, '#eee5c6');
  assert.notEqual(roadGuide.color, roadBase.color, 'default centerline must contrast with asphalt');
  assert.equal(parkingStripes.length, 4);
  assert.ok(parkingStripes.every(({ color }) => color === '#e6ddbe'));

  const authored = compile(
    'P rd avenue @0,0,0 s=8,0.08,24',
    'M avenue wd',
  );
  const authoredGuide = entityParts(authored, 'avenue').find(({ id }) => id.endsWith(':guide'));
  assert.equal(authoredGuide.color, '#c28c5e', 'an authored material still controls the marking tint');
});

test('named cast use a grounded high-fidelity body while extras retain the cheap icon', () => {
  const result = compile('C ava @0,0,0 label="Ava"', 'X 1 @3,0,0');
  const castParts = entityParts(result, 'ava');
  const extraParts = entityParts(result, 'Xt1');
  assert.equal(castParts.length, 20);
  assert.deepEqual(
    castParts.filter(({ id }) => /foot|leg|arm|hand|eye|nose/u.test(id)).map(({ id }) => id),
    [
      'ava:foot-l', 'ava:lower-leg-l', 'ava:upper-leg-l',
      'ava:foot-r', 'ava:lower-leg-r', 'ava:upper-leg-r',
      'ava:upper-arm-l', 'ava:forearm-l', 'ava:hand-l',
      'ava:upper-arm-r', 'ava:forearm-r', 'ava:hand-r',
      'ava:eye-l', 'ava:eye-r', 'ava:nose',
    ],
  );
  assert.ok(castParts.every(({ actorFidelity, semanticId }) =>
    actorFidelity === 'key-cast' && semanticId === 'actor.person.key_cast'));
  assert.deepEqual(extraParts.map(({ id }) => id), ['Xt1:leg-l', 'Xt1:leg-r', 'Xt1:torso', 'Xt1:head']);
  assert.ok(extraParts.every(({ actorFidelity, semanticId }) =>
    actorFidelity === 'representative' && semanticId === 'actor.person.extra'));
  const bounds = aggregateBounds(castParts);
  assert.ok(Math.abs(bounds.min[1]) < 1e-7);
  assert.ok(Math.abs(bounds.max[1] - 1.9) < 1e-7);
  assert.equal(result.scene.labels.filter(({ id }) => id === 'ava').length, 1);
});

test('static C and L face relations rotate named-cast nose and feet from local +Z toward the target', () => {
  const inline = compile(
    'C target @6,0,0 label="Target"',
    'C ava @0,0,0 face=target label="Ava"',
  );
  const linked = compile(
    'C target @6,0,0 label="Target"',
    'C ava @0,0,0 label="Ava"',
    'L ava face=target',
  );
  for (const result of [inline, linked]) {
    const parts = entityParts(result, 'ava');
    const nose = parts.find(({ id }) => id === 'ava:nose');
    const feet = parts.filter(({ id }) => id === 'ava:foot-l' || id === 'ava:foot-r');
    assert.ok(nose.position[0] > 0.13, 'nose points east toward target');
    assert.ok(Math.abs(nose.position[2]) < 1e-8);
    assert.ok(feet.every(({ position }) => position[0] > 0), 'feet project in the same facing direction');
    assert.ok(parts.every(({ rotation, actorForwardAxis }) =>
      Math.abs(rotation[0] - 90) < 1e-8 && actorForwardAxis.join(',') === '0,0,1'));
    assert.ok(parts.every(({ entityRotation }) => Math.abs(entityRotation[0] - 90) < 1e-8));
    assert.equal(result.worldState.entities.find(({ id }) => id === 'ava').rotation[0], 90);
  }
});

test('static face yaw recomputes after structural adjoin moves the target', () => {
  // Face is applied before structural placement. Adjoin then slides the target
  // east; the actor must re-aim so the visible nose tracks the final bearing.
  const result = compile(
    'C target @1,0,0 label="Target"',
    'C ava @0,0,0 label="Ava"',
    'L ava face=target',
    'L ava + target',
  );
  const ava = result.scene.anchorPositions.ava;
  const target = result.scene.anchorPositions.target;
  const nose = entityParts(result, 'ava').find(({ id }) => id === 'ava:nose');
  const toward = [target[0] - ava[0], target[2] - ava[2]];
  const noseForward = [nose.position[0] - ava[0], nose.position[2] - ava[2]];
  const expectedYaw = Math.atan2(toward[0], toward[1]) * 180 / Math.PI;

  assert.ok(Math.hypot(toward[0], toward[1]) > 0.5, 'adjoin must leave a measurable offset');
  assert.ok(
    noseForward[0] * toward[0] + noseForward[1] * toward[1] > 0,
    'nose must still point toward the post-adjoin target',
  );
  assert.ok(
    Math.abs(result.worldState.entities.find(({ id }) => id === 'ava').rotation[0] - expectedYaw) < 1e-6,
  );
});

test('D add C with explicit world position leaves localPosition unset', () => {
  const result = compile('D add C cy @3,0,1 label="Cy"');
  const cy = result.worldState.entities.find(({ id }) => id === 'cy');
  assert.deepEqual(cy.position, [3, 0, 1]);
  assert.equal(cy.localPosition, null);
  assert.equal(cy.parentId, null);
});

test('A face relations remain frame metadata without making the last frame globally rotate the actor', () => {
  const result = compile(
    'C east @6,0,0 label="East"',
    'C west @-6,0,0 label="West"',
    'C ava @0,0,0 label="Ava"',
    'A @t=0 ava face=east',
    'A @t=1 ava face=west',
  );
  const nose = entityParts(result, 'ava').find(({ id }) => id === 'ava:nose');
  const ava = result.scene.anchorPositions.ava;
  assert.ok(nose.position[2] > ava[2], 'the canonical actor stays on its authored +Z heading');
  assert.deepEqual(
    result.scene.timeline.frames.map((frame) => frame.actors[0].relations[0]),
    [
      { relation: 'face', target: 'east' },
      { relation: 'face', target: 'west' },
    ],
  );
});

test('room-anchored cast receive staging space before facing a room prop', () => {
  const result = compile(
    'R hs(rm=1) studio *',
    'P rk studio.sculpture @studio.rm label="Sculpture"',
    'C mara @studio.rm face=studio.sculpture label="Mara"',
  );
  const mara = result.scene.anchorPositions.mara;
  const sculpture = result.scene.anchorPositions['studio.sculpture'];
  const separation = Math.hypot(mara[0] - sculpture[0], mara[2] - sculpture[2]);
  const nose = entityParts(result, 'mara').find(({ id }) => id === 'mara:nose');
  const noseForward = [nose.position[0] - mara[0], nose.position[2] - mara[2]];
  const towardTarget = [sculpture[0] - mara[0], sculpture[2] - mara[2]];

  assert.ok(separation >= 0.7 && separation <= 1.2 + 1e-8);
  assert.ok(noseForward[0] * towardTarget[0] + noseForward[1] * towardTarget[1] > 0);
  assert.notDeepEqual(mara, sculpture, 'room container placement must not stack actor and facing target');
});

test('room cast occupancy follows resolved room IDs across aliases and delta additions', () => {
  const result = compile(
    'R hs(rm=1) studio *',
    'C ava @studio.rm label="Ava"',
    'C ben @rm label="Ben"',
    'D add C cy @studio.rm label="Cy"',
    'D add C dan @rm label="Dan"',
  );
  const positions = ['ava', 'ben', 'cy', 'dan'].map((id) => result.scene.anchorPositions[id]);
  const room = result.scene.anchorPositions['studio.rm'];
  assert.equal(new Set(positions.map(([x, , z]) => `${x.toFixed(6)},${z.toFixed(6)}`)).size, 4);
  assert.ok(positions.every(([x, , z]) => Math.hypot(x - room[0], z - room[2]) <= 1.2 + 1e-8));
});

test('cast parents resolve sequentially so a later named actor may anchor to an earlier one', () => {
  const result = compile(
    'C ava @0,0,0 label="Ava"',
    'C ben @ava label="Ben"',
  );
  assert.equal(result.scene.parenting.parents.ben, 'ava');
  assert.deepEqual(result.scene.anchorPositions.ben, result.scene.anchorPositions.ava);
});

test('D add C starts high fidelity and D pro rebuilds an extra as named cast', () => {
  const added = compile('D add C noah @0,0,0 label="Noah"');
  assert.equal(entityParts(added, 'noah').length, 20);
  assert.ok(entityParts(added, 'noah').every(({ actorFidelity }) => actorFidelity === 'key-cast'));

  const promoted = compile('X 1 @2,0,0', 'D pro Xt1=maya');
  const promotedParts = entityParts(promoted, 'maya');
  assert.equal(entityParts(promoted, 'Xt1').length, 0);
  assert.equal(promotedParts.length, 20);
  assert.ok(promotedParts.every(({ id, semanticId, actorFidelity }) =>
    id.startsWith('maya:') && semanticId === 'actor.person.key_cast' && actorFidelity === 'key-cast'));
  assert.equal(promoted.worldState.entities.find(({ id }) => id === 'maya').origin, 'promoted');
  assert.equal(promoted.resolutionManifest.aliases.Xt1, 'maya');
});

test('D pro rewrites relations and dependencies that reference the former extra ID', () => {
  const result = compile(
    'C target @6,0,0 label="Target"',
    'X 1 @0,0,0',
    'L Xt1 face=target dep=target',
    'D pro Xt1=maya',
  );
  assert.ok(result.scene.relations.some(({ source, target }) => source === 'maya' && target === 'target'));
  assert.ok(result.scene.relations.every(({ source, target }) => source !== 'Xt1' && target !== 'Xt1'));
  assert.deepEqual(result.scene.hermetic.dependencies, [
    { source: 'maya', target: 'target', mode: 'atomic-hermetic-cluster' },
  ]);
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
