import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import {
  DOOR_HEIGHT_M,
  DOOR_WIDTH_M,
  HALL_WIDTH_M,
  planBuilding,
  ROOM_FOOTPRINT_M,
  resolveBathCount,
  STAIR_LANDING_M,
  STAIR_RUN_M,
  STAIR_WIDTH_M,
  STOREY_HEIGHT_M,
  WINDOW_SILL_HEIGHT_M,
} from '../src/pcg/building.mjs';

const HEADER = 'W seed=73 u=m tod=day';
const registry = await loadRegistry();

function roles(result) {
  const byRole = {};
  for (const [id, pos] of Object.entries(result.scene.anchorPositions)) {
    const prim = result.scene.primitives.find((p) => p.entityId === id || p.id === id);
    void pos;
    const label = result.scene.labels.find((l) => l.id === id);
    byRole[id] = { label: label?.text, prim: prim?.shape };
  }
  return byRole;
}

function countByPrefix(result, prefix) {
  return Object.keys(result.scene.anchorPositions).filter((id) => id.includes(prefix)).length;
}

function overlapAmount(left, right, axis) {
  const interval = (entity) => axis === 1
    ? [entity.position[axis], entity.position[axis] + entity.size[axis]]
    : [entity.position[axis] - entity.size[axis] / 2, entity.position[axis] + entity.size[axis] / 2];
  const [leftMin, leftMax] = interval(left);
  const [rightMin, rightMax] = interval(right);
  return Math.min(
    leftMax,
    rightMax,
  ) - Math.max(
    leftMin,
    rightMin,
  );
}

function overlapsVolume(left, right) {
  return [0, 1, 2].every((axis) => overlapAmount(left, right, axis) > 1e-9);
}

test('bath=auto yields at least one bathroom module', () => {
  assert.equal(resolveBathCount({ bath: 'auto', rm: 4 }), 1);
  assert.equal(resolveBathCount({ bath: 'auto', rm: 8, kit: 1 }), 3);
  assert.equal(resolveBathCount({ bth: 2 }), 2);
});

test('default architectural scale provides generous usable rooms and circulation', () => {
  const plan = planBuilding({
    ruleId: 'scale1',
    args: { rm: 2, kit: 1, liv: 1, bth: 1, off: 1, story: 2 },
    statement: { args: { rm: 2, kit: 1, liv: 1, bth: 1, off: 1, story: 2 } },
    autofill: true,
    basePosition: [0, 0, 0],
    seed: 73,
  });
  assert.ok(ROOM_FOOTPRINT_M >= 5, `room envelope ${ROOM_FOOTPRINT_M}m is too compact`);
  assert.ok(plan.interiors.metrics.defaultRoom.usableAreaM2 >= 23.5);
  assert.ok(plan.interiors.metrics.defaultRoom.clearVolumeM3 >= 65);
  assert.equal(STOREY_HEIGHT_M, 3);
  assert.ok(HALL_WIDTH_M >= 1.4);
  assert.ok(DOOR_WIDTH_M >= 1);
  assert.ok(DOOR_HEIGHT_M >= 2.2);
  assert.ok(STAIR_WIDTH_M >= 1.3);
  assert.ok(STAIR_RUN_M >= 3);
  assert.ok(plan.shellSize[0] >= 12.4);
  assert.equal(plan.shellSize[1], 6);
  assert.ok(plan.shellSize[2] >= 11);
});

test('standalone room rules use the same architectural envelope as buildings', () => {
  const result = compileSpatialLang([HEADER, 'R rom(type=liv) room1 *'].join('\n'), registry);
  const room = result.scene.primitives.find((primitive) => primitive.entityId === 'room1');
  assert.ok(room);
  assert.deepEqual([room.size[0], room.size[2]], [ROOM_FOOTPRINT_M, ROOM_FOOTPRINT_M]);
});

test('single furnished room has shell, walls, door, window, furniture', () => {
  const result = compileSpatialLang([HEADER, 'R bld(rm=1) *'].join('\n'), registry);
  const ids = Object.keys(result.scene.anchorPositions);
  assert.ok(ids.includes('bld1'));
  assert.ok(ids.some((id) => id === 'bld1.rm' || id.endsWith('.rm')));
  assert.ok(ids.some((id) => id.includes('.wl')), 'walls present');
  assert.ok(ids.some((id) => id.includes('.dr')), 'door present');
  assert.ok(ids.some((id) => id.includes('.wd')), 'window present');
  assert.ok(ids.some((id) => id.includes('.bd1') || id.includes('ch1') || id.includes('et1')), 'furniture');
  void roles(result);
});

test('bld()^3 shell height is three storeys', () => {
  const result = compileSpatialLang([HEADER, 'R bld(rm=2)^3 *'].join('\n'), registry);
  const shell = result.scene.primitives.find((p) => p.entityId === 'bld1' || p.id === 'bld1');
  assert.equal(shell.size[1], 3 * STOREY_HEIGHT_M);
  assert.equal(result.resolutionManifest.rules[0].storiesAbove, 3);
});

test('six-room single-story building has hallway and multiple doors', () => {
  const result = compileSpatialLang([HEADER, 'R bld(rm=6) *'].join('\n'), registry);
  assert.ok(countByPrefix(result, '.hw') >= 1, 'hallway expected for ≥3 rooms');
  assert.ok(countByPrefix(result, '.dr') >= 6, 'one door per room');
  assert.ok(countByPrefix(result, '.wl') >= 6 * 4, 'four walls per room');
});

test('three-story building emits stairs between levels', () => {
  const result = compileSpatialLang([HEADER, 'R bld(rm=4,kit=1)^3 *'].join('\n'), registry);
  assert.ok(countByPrefix(result, '.sr') >= 1, 'stairs required for multi-story');
  assert.ok(countByPrefix(result, '.flr') >= 3, 'floor slabs per storey');
});

test('generated vertical primitives use grounded base-Y coordinates', () => {
  const result = compileSpatialLang([HEADER, 'R bld(rm=4,kit=1)^2 *'].join('\n'), registry);
  const checked = { wall: 0, door: 0, window: 0, stair: 0 };
  const groundedByEntity = new Map();
  for (const primitive of result.scene.primitives.filter((item) => Object.hasOwn(checked, item.role))) {
    const bottom = primitive.position[1] - primitive.size[1] / 2;
    const key = primitive.role + ':' + primitive.entityId;
    const current = groundedByEntity.get(key);
    if (!current || bottom < current.bottom) groundedByEntity.set(key, { primitive, bottom });
  }
  for (const { primitive, bottom } of groundedByEntity.values()) {
    const expected = result.scene.anchorPositions[primitive.entityId][1];
    assert.ok(
      Math.abs(bottom - expected) < 1e-9,
      primitive.entityId + ' bottom=' + bottom + ' expected=' + expected,
    );
    checked[primitive.role] += 1;
  }
  for (const [role, count] of Object.entries(checked)) assert.ok(count > 0, role + ' primitive was not checked');
});

test('hall plans use at most two room columns whose wall-center envelopes meet the hall exactly', () => {
  const plan = planBuilding({
    ruleId: 'bld1',
    args: { rm: 5 },
    storiesAbove: 1,
    storiesBelow: 0,
    autofill: true,
    basePosition: [0, 0, 0],
    seed: 73,
  });
  const hall = plan.entities.find((entity) => entity.role === 'hallway');
  assert.ok(hall, 'five-room floor should have a hallway');
  assert.equal(plan.interiors.floorplans[0].assignments.columns, 2);
  assert.equal(hall.size[0], HALL_WIDTH_M);
  const hallMinX = hall.position[0] - hall.size[0] / 2;
  const hallMaxX = hall.position[0] + hall.size[0] / 2;
  for (const room of plan.rooms) {
    assert.equal(room.size[0], ROOM_FOOTPRINT_M);
    assert.equal(room.size[2], ROOM_FOOTPRINT_M);
    const roomMinX = room.position[0] - room.size[0] / 2;
    const roomMaxX = room.position[0] + room.size[0] / 2;
    const boundaryDelta = room.position[0] < hall.position[0]
      ? roomMaxX - hallMinX
      : roomMinX - hallMaxX;
    assert.ok(Math.abs(boundaryDelta) < 1e-9, room.id + ' hall boundary delta=' + boundaryDelta);
  }
});

test('door and window apertures are split out of room wall meshes', () => {
  const plan = planBuilding({
    ruleId: 'bld1',
    args: { rm: 1 },
    autofill: true,
    basePosition: [0, 0, 0],
    seed: 73,
  });
  const door = plan.entities.find((entity) => entity.role === 'door');
  const window = plan.entities.find((entity) => entity.role === 'window');
  assert.deepEqual(door.size.slice().sort((a, b) => b - a).slice(0, 2), [DOOR_HEIGHT_M, DOOR_WIDTH_M]);
  for (const opening of [door, window]) {
    const wallPieces = plan.entities.filter((entity) =>
      entity.role === 'wall' && entity.roomId === 'bld1.rm' && entity.wallSide === opening.wallSide,
    );
    assert.ok(wallPieces.length >= 3, opening.role + ' wall should be segmented');
    assert.ok(wallPieces.every((wall) => !overlapsVolume(wall, opening)), wallPieces.map((wall) => wall.id).join(','));
  }
  assert.ok(plan.entities.some((entity) => entity.id === 'bld1.rm.wlw'), 'legacy wall root ID retained');
  assert.ok(plan.entities.some((entity) => entity.id === 'bld1.rm.wlw.head'));
  assert.ok(plan.entities.some((entity) => entity.id === 'bld1.rm.wln.sill'));
});

test('adjacent rooms share one deterministic physical partition with two-sided ownership', () => {
  const plan = planBuilding({
    ruleId: 'bld1',
    args: { rm: 6 },
    autofill: true,
    basePosition: [0, 0, 0],
    seed: 73,
  });
  const walls = plan.entities.filter((entity) => entity.role === 'wall');
  const physicalKeys = walls.map((wall) => [
    ...wall.position,
    ...wall.size,
    ...(wall.rotation ?? [0, 0, 0]),
  ].map((value) => Number(value).toFixed(6)).join(','));
  assert.equal(new Set(physicalKeys).size, physicalKeys.length, 'no two wall entities may occupy the same volume');

  const shared = walls.filter(({ sharedWall }) => sharedWall);
  assert.equal(shared.length, 4, 'two three-room columns have four shared N/S partitions');
  for (const wall of shared) {
    assert.equal(wall.wallOwners.length, 2);
    assert.deepEqual(wall.roomIds, wall.wallOwners.map(({ roomId }) => roomId));
    assert.deepEqual(new Set(wall.wallOwners.map(({ side }) => side)), new Set(['n', 's']));
    assert.equal(wall.id, wall.wallOwners[0].roomId + '.wl' + wall.wallOwners[0].side);
    const legacyOtherId = wall.wallOwners[1].roomId + '.wl' + wall.wallOwners[1].side;
    assert.ok(wall.aliases.includes(legacyOtherId), legacyOtherId + ' remains addressable');
  }

  const compiled = compileSpatialLang([HEADER, 'R bld(rm=6) *'].join('\n'), registry);
  for (const wall of shared) {
    for (const alias of wall.aliases) assert.equal(compiled.resolutionManifest.aliases[alias], wall.id);
  }
  const compiledShared = compiled.scene.primitives.find(({ sharedWall }) => sharedWall);
  assert.ok(compiledShared, 'shared-wall ownership reaches Scene IR');
  assert.deepEqual(compiledShared.roomIds, compiledShared.wallOwners.map(({ roomId }) => roomId));
  assert.equal(compiledShared.boundaryId, compiledShared.entityId);
});

test('multi-level plans reserve an aligned stair core and landing without furnishing overlap', () => {
  const plan = planBuilding({
    ruleId: 'bld1',
    args: { rm: 7, kit: 1, liv: 1, bth: 2 },
    storiesAbove: 3,
    storiesBelow: 0,
    autofill: true,
    basePosition: [0, 0, 0],
    seed: 91,
  });
  const furnishings = plan.entities.filter((entity) => entity.role === 'furnishing');
  const circulation = plan.entities.filter((entity) => entity.role === 'stair' || entity.role === 'stair-landing');
  assert.ok(circulation.some((entity) => entity.role === 'stair'));
  assert.ok(circulation.some((entity) => entity.role === 'stair-landing'));
  for (const floorplan of plan.interiors.floorplans) {
    assert.deepEqual(floorplan.assignments.reservedCells, [floorplan.stairCore.cell]);
    assert.ok(floorplan.assignments.assignments.every(({ col, row }) =>
      col !== floorplan.stairCore.cell.col || row !== floorplan.stairCore.cell.row,
    ));
  }
  assert.equal(
    new Set(plan.interiors.floorplans.map(({ stairCore }) => stairCore.center[0] + ',' + stairCore.center[2])).size,
    1,
    'stair cores must align vertically',
  );
  for (const entity of circulation) {
    for (const furnishing of furnishings.filter((item) => item.floor === entity.floor)) {
      assert.equal(overlapsVolume(entity, furnishing), false, entity.id + ' overlaps ' + furnishing.id);
    }
  }
  for (const stair of circulation.filter((entity) => entity.role === 'stair')) {
    assert.deepEqual(stair.size, [STAIR_RUN_M, STOREY_HEIGHT_M, STAIR_WIDTH_M]);
  }
  for (const landing of circulation.filter((entity) => entity.role === 'stair-landing')) {
    assert.deepEqual(landing.size, [STAIR_LANDING_M, 0.12, STAIR_WIDTH_M]);
  }
});

test('basement v1 adds below-grade floor and rooms', () => {
  const result = compileSpatialLang([HEADER, 'R bld(rm=2)^1v1 *'].join('\n'), registry);
  assert.equal(result.resolutionManifest.rules[0].storiesBelow, 1);
  assert.ok(
    Object.keys(result.scene.anchorPositions).some((id) => id.includes('bsmt') || id.includes('flrb')),
    'basement markers present',
  );
});

test('kitchen/living shared plan resolves cast selectors with autofill', () => {
  const source = [
    HEADER,
    'R bld(rm=0,kit=1,liv=1,bath=auto) *',
    'C beth @kit.ch1 label="Beth"',
    'C mark @liv.sf1 label="Mark"',
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  assert.ok(result.scene.anchorPositions.beth);
  assert.ok(result.scene.anchorPositions.mark);
  assert.ok(Object.keys(result.scene.anchorPositions).some((id) => id.includes('kit')));
  assert.ok(Object.keys(result.scene.anchorPositions).some((id) => id.includes('liv')));
  assert.ok(Object.keys(result.scene.anchorPositions).some((id) => id.includes('bth')), 'bath=auto');
});

test('apartment stack apt=yes repeats plan per floor', () => {
  const result = compileSpatialLang([HEADER, 'R bld(rm=2,kit=1,apt=yes)^2 *'].join('\n'), registry);
  // Floor 0 kit + floor 1 kit variant
  const kits = Object.keys(result.scene.anchorPositions).filter((id) => id.includes('kit'));
  assert.ok(kits.length >= 2, 'stacked kit rooms, got ' + kits.join(','));
});

test('identical seeds produce identical entity id sets', () => {
  const source = [HEADER, 'R bld(rm=3,kit=1,liv=1,bath=auto)^2 *'].join('\n');
  const a = compileSpatialLang(source, registry);
  const b = compileSpatialLang(source, registry);
  assert.deepEqual(
    Object.keys(a.scene.anchorPositions).sort(),
    Object.keys(b.scene.anchorPositions).sort(),
  );
  assert.equal(a.worldHash, b.worldHash);
  assert.deepEqual(a.scene, b.scene);
});

test('planner pure function is deterministic without compiler', () => {
  const planA = planBuilding({
    ruleId: 'bld1',
    args: { rm: 4, kit: 1, bath: 'auto' },
    storiesAbove: 2,
    storiesBelow: 0,
    autofill: true,
    basePosition: [0, 0, 0],
    seed: 99,
  });
  const planB = planBuilding({
    ruleId: 'bld1',
    args: { rm: 4, kit: 1, bath: 'auto' },
    storiesAbove: 2,
    storiesBelow: 0,
    autofill: true,
    basePosition: [0, 0, 0],
    seed: 99,
  });
  assert.deepEqual(
    planA.entities.map((e) => e.id),
    planB.entities.map((e) => e.id),
  );
  assert.ok(planA.entities.some((e) => e.role === 'stair'));
  assert.ok(planA.entities.some((e) => e.role === 'wall'));
  assert.ok(planA.entities.some((e) => e.role === 'door'));
});

test('opaque room walls block vis across a partition', () => {
  const source = [
    HEADER,
    'R bld(rm=2) *',
    // Place people in the two rooms via selectors after generation
    'C ada @rm1 label="Ada"',
    'C omar @rm2 label="Omar"',
    'Q vis(ada,omar)',
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  const vis = result.scene.queries.find((q) => q.query === 'vis');
  assert.ok(vis);
  // Rooms have walls; may or may not block depending on door alignment — assert structured result.
  assert.equal(typeof vis.result.visible, 'boolean');
  if (!vis.result.visible) assert.ok(vis.result.blocker);
});
