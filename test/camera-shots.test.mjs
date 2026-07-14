import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import {
  INTERIOR_CAMERA_METRICS,
  PERSON_CLOSE_CAMERA_METRICS,
  compileShot,
  expandAutoMacro,
} from '../src/camera/compiler.mjs';

const HEADER = 'W seed=11 u=m tod=day';
const registry = await loadRegistry();

test('compileShot produces distinct eye positions per operation', () => {
  const target = { id: 'lab', position: [0, 0, 0], center: [0, 1, 0], top: [0, 2, 0], size: [10, 5, 8], kind: 'object' };
  const close = compileShot('close', target, 0, {});
  const wide = compileShot('wide', target, 0, {});
  const orbit = compileShot('orbit', target, 0, { a: 45 });
  assert.ok(close.eye && close.look);
  assert.notDeepEqual(close.eye, wide.eye);
  assert.notDeepEqual(wide.eye, orbit.eye);
  assert.equal(orbit.args.a, 45);
});

test('room close shots expose the furnished volume without changing subject close-ups', () => {
  const room = {
    id: 'home.kit',
    position: [0, 0.1, 0],
    center: [0, 1.25, 0],
    top: [0, 2.9, 0],
    size: [4.1, 2.8, 4.1],
    kind: 'kit',
    role: 'room',
    floor: 1,
  };
  const subject = {
    id: 'ada',
    position: [0, 0, 0],
    center: [0, 0.45, 0],
    top: [0, 1.8, 0],
    size: [0.6, 1.8, 0.4],
    kind: 'person',
    role: null,
    floor: null,
    rotation: [90, 0, 0],
  };
  const roomShot = compileShot('close', room, 0, {});
  const subjectShot = compileShot('close', subject, 0, {});

  assert.deepEqual(INTERIOR_CAMERA_METRICS, {
    clearHeightM: 2.8,
    storeyHeightM: 3,
    lookHeightM: 1.15,
    pitchDeg: 26,
    fovDeg: 50,
    minimumDistanceM: 5,
    distanceScale: 1.2,
  });
  assert.equal(roomShot.fov, INTERIOR_CAMERA_METRICS.fovDeg);
  assert.deepEqual(roomShot.visibility, {
    story: 2,
    targetFloor: 1,
    targetRoomId: 'home.kit',
    roomEnvelopeM: [4.1, 4.1],
    clearHeightM: 2.8,
    occlusionMode: 'target-room',
    hideCeiling: true,
    hideRoof: true,
    hideOccludingNearWalls: true,
    interior: true,
  });
  assert.equal(subjectShot.fov, PERSON_CLOSE_CAMERA_METRICS.fovDeg);
  assert.ok(Math.hypot(...subjectShot.eye.map((value, axis) => value - subjectShot.look[axis])) >= 3.25);
  assert.ok(subjectShot.eye[0] > subjectShot.look[0] && subjectShot.eye[2] < subjectShot.look[2], 'camera uses a three-quarter view relative to actor facing');
  assert.equal(subjectShot.visibility, undefined);
});

test('named cast close shots inherit their containing room cutaway', () => {
  const result = compileSpatialLang([
    HEADER,
    'R hs(kit=1,liv=1) home *',
    'C ada @home.kit.ch1 label="Ada"',
    'K @t=0 close(ada)',
  ].join('\n'), registry);
  const [shot] = result.scene.cameras;

  assert.equal(shot.target, 'ada');
  assert.equal(shot.fov, PERSON_CLOSE_CAMERA_METRICS.fovDeg, 'cast stays the close-up subject with head-to-toe margin');
  assert.ok(
    Math.min(Math.abs(shot.eye[0] - shot.look[0]), Math.abs(shot.eye[2] - shot.look[2])) < 1e-8,
    'interior cast camera aligns to one wall normal so only that plane needs removal',
  );
  assert.deepEqual(shot.visibility, {
    story: 1,
    targetFloor: 0,
    targetRoomId: 'home.kit',
    roomEnvelopeM: [4.5, 4.5],
    clearHeightM: 2.8,
    occlusionMode: 'target-room',
    hideCeiling: true,
    hideRoof: true,
    hideOccludingNearWalls: true,
    interior: true,
  });
});

test('K shots compile to eye/look/fov in Scene IR', () => {
  const source = [
    HEADER,
    'P hs lab @0,0,0 s=10,8,4 label="Lab"',
    'C ada @-2,0,-3 label="Ada"',
    'K @t=0 close(ada)',
    'K @t=0 orbit(lab,a=30)',
    'K @t=1 wide(lab)',
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  assert.equal(result.scene.cameras.length, 3);
  for (const shot of result.scene.cameras) {
    assert.ok(Array.isArray(shot.eye) && shot.eye.length === 3);
    assert.ok(Array.isArray(shot.look) && shot.look.length === 3);
    assert.ok(shot.fov > 0);
    assert.ok(shot.operation);
  }
  const ops = result.scene.cameras.map((s) => s.operation).sort();
  assert.deepEqual(ops, ['close', 'orbit', 'wide']);
});

test('district cameras frame dotted descendants instead of clipping to the parent slab', () => {
  const result = compileSpatialLang([
    HEADER,
    'P pz plaza @0,0,0',
    'P hs plaza.shop_e @18,0,0',
    'P hs plaza.shop_w @-18,0,0',
    'K @t=0 high(plaza)',
  ].join('\n'), registry);
  const [shot] = result.scene.cameras;
  assert.ok(shot.framingEnvelopeM[0] >= 46);
  assert.deepEqual(shot.framingEntityIds.sort(), ['plaza', 'plaza.shop_e', 'plaza.shop_w']);
  assert.ok(shot.eye[1] > 90, 'high shot rises enough to frame the whole district');
});

test('cut shots fit the building envelope instead of distant dotted site children', () => {
  const result = compileSpatialLang([
    HEADER,
    'R hs(kit=1,liv=1) home *',
    'P tr home.site_tree @100,0,0',
    'K cut(home,story=1) @t=0',
  ].join('\n'), registry);
  const [shot] = result.scene.cameras;
  const building = result.worldState.entities.find(({ id }) => id === 'home');
  const distance = Math.hypot(...shot.eye.map((value, axis) => value - shot.look[axis]));

  assert.ok(distance < 30, 'cut framing uses the building shell instead of the aggregate descendant extent');
  assert.deepEqual(
    shot.visibility.targetEnvelopeM,
    [building.size[0], building.size[2]],
    'cut framing follows the current generated building envelope',
  );
});

test('equal-time K shots retain authored order', () => {
  const source = [
    HEADER,
    'P hs lab @0,0,0 s=10,8,4 label="Lab"',
    'C ada @-2,0,-3 label="Ada"',
    'K @t=0 wide(lab)',
    'K @t=0 close(ada)',
    'K @t=0 orbit(lab,a=30)',
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  assert.deepEqual(result.scene.cameras.map((shot) => shot.operation), ['wide', 'close', 'orbit']);
  assert.deepEqual(
    result.canonicalSource.split('\n').filter((line) => line.startsWith('K ')),
    ['K @t=0 wide(lab)', 'K @t=0 close(ada)', 'K @t=0 orbit(lab,a=30)'],
  );
  const roundTrip = compileSpatialLang(result.canonicalSource, registry);
  assert.deepEqual(roundTrip.scene.cameras.map((shot) => shot.operation), ['wide', 'close', 'orbit']);
});

test('auto(int) expands to interior close shots', () => {
  const source = [
    HEADER,
    'R bld(rm=2,kit=1) *',
    'K @t=0 auto(int)',
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  const roomIds = new Set(result.resolutionManifest.rules[0].rooms);
  assert.ok(result.scene.cameras.length >= 1);
  assert.ok(result.scene.cameras.every((s) => s.macro === 'auto(int)' || s.operation === 'close'));
  assert.ok(result.scene.cameras.every((s) => s.eye && s.look));
  assert.ok(result.scene.cameras.every((s) => roomIds.has(s.target)), 'auto(int) must target room entities only');
  assert.ok(result.scene.cameras.every((s) => s.look[1] >= 1), 'room cameras look into the occupied volume');
  assert.ok(result.scene.cameras.every((s) => s.eye[1] > s.look[1]), 'room cameras look slightly downward');
  assert.ok(result.scene.cameras.every((s) => s.fov === 50), 'room cameras retain furnishing context');
  assert.ok(result.scene.cameras.every((s) => s.visibility?.interior === true));
  assert.ok(result.scene.cameras.every((s) => s.visibility?.targetRoomId === s.target));
  assert.ok(result.scene.cameras.every((s) => s.visibility?.occlusionMode === 'target-room'));
  assert.ok(result.scene.cameras.every((s) => s.visibility?.hideCeiling === true));
  assert.ok(result.scene.cameras.every((s) => s.visibility?.hideRoof === true));
  assert.ok(result.scene.cameras.every((s) => s.visibility?.hideOccludingNearWalls === true));
  assert.ok(result.scene.cameras.every((s) => Array.isArray(s.framingEnvelopeM) && s.framingEnvelopeM.length === 3));
  assert.ok(result.scene.cameras.every((s) => Array.isArray(s.framingEntityIds) && s.framingEntityIds.includes(s.target)));
});

test('auto(int) prioritizes distinctive functional rooms before generic bedrooms', () => {
  const source = [
    HEADER,
    'R hs(rm=5,kit=1,liv=1,bth=2,off=1)^2 center *',
    'K @t=0 auto(int)',
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  assert.deepEqual(result.scene.cameras.map((shot) => shot.target), ['center.kit', 'center.liv', 'center.off']);
  assert.ok(result.scene.cameras.every((shot) => shot.eye[1] > 4), 'functional room cameras use a clear high cutaway angle');
});

test('auto(int) ignores room-descendant walls and uses a virtual room volume', () => {
  const entities = new Map([
    ['home.rm', { id: 'home.rm', role: 'room', position: [0, 0.1, 0], size: [4.1, 0.12, 4.1], deleted: false }],
    ['home.rm.wln', { id: 'home.rm.wln', role: 'wall', position: [0, 1.4, -2], size: [4, 2.8, 0.15], deleted: false }],
    ['home.rm.wls', { id: 'home.rm.wls', role: 'wall', position: [0, 1.4, 2], size: [4, 2.8, 0.15], deleted: false }],
  ]);
  const shots = expandAutoMacro('int', entities, 0);
  assert.equal(shots.length, 1);
  assert.equal(shots[0].target, 'home.rm');
  assert.ok(shots[0].look[1] >= 1.1);
  assert.ok(shots[0].eye[1] >= 2);
});

test('auto(ext) and auto(orb) expand deterministically', () => {
  const source = [
    HEADER,
    'R bld(rm=2)^2 *',
    'R city(hs=3,sy=1,pz=1,dn=5)',
    'K @t=0 auto(ext)',
    'K @t=0 auto(orb)',
  ].join('\n');
  const a = compileSpatialLang(source, registry);
  const b = compileSpatialLang(source, registry);
  assert.deepEqual(a.scene.cameras, b.scene.cameras);
  assert.ok(a.scene.cameras.some((s) => s.macro === 'auto(ext)'));
  assert.ok(a.scene.cameras.some((s) => s.macro === 'auto(orb)'));
});

test('expandAutoMacro falls back when no rooms exist', () => {
  const entities = new Map([
    ['solo', { id: 'solo', position: [1, 0, 1], size: [2, 2, 2], kind: 'object', deleted: false }],
  ]);
  const shots = expandAutoMacro('int', entities, 0);
  assert.ok(shots.length >= 1);
  assert.ok(shots[0].eye);
});
