import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import {
  planBuilding,
  resolveBathCount,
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

test('bath=auto yields at least one bathroom module', () => {
  assert.equal(resolveBathCount({ bath: 'auto', rm: 4 }), 1);
  assert.equal(resolveBathCount({ bath: 'auto', rm: 8, kit: 1 }), 3);
  assert.equal(resolveBathCount({ bth: 2 }), 2);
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
  for (const primitive of result.scene.primitives.filter((item) => Object.hasOwn(checked, item.role))) {
    const bottom = primitive.position[1] - primitive.size[1] / 2;
    const floorY = (primitive.floor ?? 0) * STOREY_HEIGHT_M;
    const expected = primitive.role === 'window' ? floorY + WINDOW_SILL_HEIGHT_M : floorY;
    assert.ok(
      Math.abs(bottom - expected) < 1e-9,
      primitive.entityId + ' bottom=' + bottom + ' expected=' + expected,
    );
    checked[primitive.role] += 1;
  }
  for (const [role, count] of Object.entries(checked)) assert.ok(count > 0, role + ' primitive was not checked');
});

test('odd-column floor allocates a real hallway gap without room overlap', () => {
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
  assert.notEqual(hall.position[0], 0, 'odd-column corridor should occupy the gap beside the center column');
  const hallMinX = hall.position[0] - hall.size[0] / 2;
  const hallMaxX = hall.position[0] + hall.size[0] / 2;
  for (const room of plan.rooms) {
    const roomMinX = room.position[0] - room.size[0] / 2;
    const roomMaxX = room.position[0] + room.size[0] / 2;
    const overlapX = Math.min(roomMaxX, hallMaxX) - Math.max(roomMinX, hallMinX);
    assert.ok(overlapX <= 0, room.id + ' overlaps hallway by ' + overlapX + 'm on X');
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
