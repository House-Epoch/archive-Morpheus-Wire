import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import {
  INTERIOR_CAMERA_METRICS,
  PERSON_CLOSE_CAMERA_METRICS,
  compileShot,
  expandAutoMacro,
  synthesizeSettlementTour,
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
    pitchDeg: 22,
    fovDeg: 50,
    minimumDistanceM: 4.6,
    distanceScale: 0.95,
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
    roomEnvelopeM: [5, 5],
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

test('exterior landmark wide and orbit shots retain neighborhood context', () => {
  const landmark = {
    id: 'station',
    position: [0, 0, 0],
    center: [0, 7, 0],
    top: [0, 14, 0],
    size: [28, 14, 16],
    kind: 'object',
    role: null,
    semanticId: 'prefab.building.house',
  };
  const wide = compileShot('wide', landmark, 0, {});
  const orbit = compileShot('orbit', landmark, 0, { a: 42 });
  const distance = (shot) => Math.hypot(...shot.eye.map((value, axis) => value - shot.look[axis]));

  assert.ok(distance(wide) >= 35, 'wide framing leaves room for streets and neighboring massing');
  assert.ok(distance(orbit) >= 34, 'orbit framing remains a contextual district view');
});

test('high exterior views retain roofs while high interior views keep a target-room cutaway', () => {
  const exterior = compileShot('high', {
    id: 'plaza',
    position: [0, 0, 0],
    center: [0, 0.5, 0],
    top: [0, 1, 0],
    size: [24, 1, 24],
    kind: 'object',
    role: 'module',
  }, 0, {});
  const interior = compileShot('high', {
    id: 'home.kit',
    position: [0, 0.1, 0],
    center: [0, 1.25, 0],
    top: [0, 2.9, 0],
    size: [4.5, 2.8, 4.5],
    kind: 'kit',
    role: 'room',
    floor: 0,
  }, 0, {});

  assert.deepEqual(exterior.visibility, { overhead: true });
  assert.equal(interior.visibility.overhead, true);
  assert.equal(interior.visibility.interior, true);
  assert.equal(interior.visibility.hideCeiling, true);
  assert.equal(interior.visibility.hideRoof, true);
  assert.equal(interior.visibility.targetRoomId, 'home.kit');
});

test('camera-free regional settlements receive a deterministic overview-and-focus tour', () => {
  const source = [
    'W seed=31415 u=m tod=day scope=region',
    'R stl(pop=15000,dn=9) harbor',
  ].join('\n');
  const first = compileSpatialLang(source, registry);
  const second = compileSpatialLang(source, registry);

  assert.deepEqual(first.scene.cameras, second.scene.cameras);
  assert.deepEqual(first.scene.cameras.map((shot) => shot.operation), ['high', 'wide', 'orbit']);
  assert.deepEqual(first.scene.cameras.map((shot) => shot.time), [0, 1, 2]);
  assert.ok(first.scene.cameras.every((shot) => shot.macro === 'implicit(settlement)'));
  assert.equal(first.scene.cameras[0].target, 'settlement:harbor');
  assert.equal(first.scene.cameras[0].visibility.hideRoof, undefined);
  assert.ok(first.scene.cameras.slice(1).every((shot) => shot.target.startsWith('harbor.')));
  assert.ok(first.scene.cameras.every((shot) => shot.framingEntityIds.length >= 1));
});

test('settlement shots frame the occupied core instead of the reserved mile context', () => {
  const result = compileSpatialLang([
    'W seed=52791 u=m tod=day scope=region',
    'R stl(pop=7200,hs=20,sy=2,pz=2,dn=7,morph=suburban) civic1',
    'K @t=0 high(civic1)',
    'K @t=0 orbit(civic1,a=36)',
  ].join('\n'), registry);
  assert.equal(result.scene.cameras.length, 2);
  for (const shot of result.scene.cameras) {
    const [width, , depth] = shot.framingEnvelopeM;
    assert.ok(
      Math.max(width, depth) < 1000,
      shot.operation + ' framing envelope must track the built extent, not the 1609 m context',
    );
    const distance = Math.hypot(...shot.eye.map((value, axis) => value - shot.look[axis]));
    assert.ok(distance < 900, shot.operation + ' camera distance stays near the occupied core');
  }
});

test('an authored K statement suppresses the implicit settlement tour', () => {
  const result = compileSpatialLang([
    'W seed=27182 u=m tod=day scope=region',
    'R stl(pop=15000,dn=9) harbor',
    'K @t=0 wide(harbor.pz1)',
  ].join('\n'), registry);

  assert.equal(result.scene.cameras.length, 1);
  assert.equal(result.scene.cameras[0].operation, 'wide');
  assert.equal(result.scene.cameras[0].target, 'harbor.pz1');
  assert.equal(result.scene.cameras[0].macro, null);
});

test('settlement synthesis leaves camera-free non-settlement scenes to the renderer fallback', () => {
  const entities = new Map([
    ['solo', { id: 'solo', position: [0, 0, 0], size: [2, 2, 2], deleted: false, semanticId: 'prefab.building.house' }],
  ]);
  assert.deepEqual(synthesizeSettlementTour(entities), []);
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
  assert.ok(result.scene.cameras.every((shot) => {
    const localEyeHeight = shot.eye[1] - (shot.visibility?.targetFloor ?? 0) * INTERIOR_CAMERA_METRICS.storeyHeightM;
    return localEyeHeight > 2.8 && localEyeHeight < 4;
  }), 'functional room cameras use a shallow architectural perspective on every storey');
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

test('presentation tour adds bounded exterior quadrants, floor cuts, and multi-angle interiors', () => {
  const source = [
    HEADER,
    'R hs(rm=3,kit=1,liv=1,bth=2,off=1)^2 scalehome *',
    'C ada @scalehome.liv label="Ada"',
  ].join('\n');
  const canonical = compileSpatialLang(source, registry);
  const presented = compileSpatialLang(source, registry, { presentationTour: true, presentationMaxShots: 20 });
  assert.equal(presented.worldHash, canonical.worldHash, 'presentation cameras do not mutate canonical world state');
  assert.equal(presented.canonicalSource, canonical.canonicalSource);
  assert.equal(presented.scene.presentation.cameraCount, 20);
  assert.equal(presented.scene.presentation.authoredCameraCount, 0);
  assert.deepEqual(
    presented.scene.cameras.filter((shot) => shot.operation === 'orbit' && shot.target === 'scalehome')
      .map((shot) => shot.args.a),
    [35, 125, 215, 305],
  );
  assert.deepEqual(
    presented.scene.cameras.filter((shot) => shot.operation === 'cut').map((shot) => shot.args.story),
    [1, 2],
  );
  const kitchenAngles = presented.scene.cameras
    .filter((shot) => shot.operation === 'close' && shot.target === 'scalehome.kit')
    .map((shot) => shot.args.a);
  assert.deepEqual(kitchenAngles, [25, 145, 265]);
  assert.ok(presented.scene.cameras.every((shot) => shot.macro === 'implicit(presentation)'));
});

test('regional presentation uses one root overview then local keyed exterior angles', () => {
  const source = [
    HEADER + ' scope=region',
    'R stl(pop=900,dn=4,fill=0,morph=suburban) town',
    'P hs town.library @-60,0,35 s=30,12,18 label="Library"',
    'P hs town.clinic @-20,0,35 s=24,10,14 label="Clinic"',
    'K @t=0 high(town)',
  ].join('\n');
  const presented = compileSpatialLang(source, registry, { presentationTour: true, presentationMaxShots: 12 });
  const rootShots = presented.scene.cameras.filter((shot) => shot.target === 'settlement:town');
  assert.equal(rootShots.length, 1);
  assert.equal(rootShots[0].operation, 'high');
  assert.equal(presented.scene.cameras.some((shot) => shot.target === 'town.library' && shot.operation === 'wide'), true);
  assert.equal(presented.scene.cameras.some((shot) => shot.target === 'town.library' && shot.operation === 'orbit'), true);
  assert.equal(presented.scene.cameras.some((shot) => shot.target === 'town' && shot.operation === 'orbit'), false);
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
