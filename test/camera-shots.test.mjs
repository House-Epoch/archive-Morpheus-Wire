import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import { compileShot, expandAutoMacro } from '../src/camera/compiler.mjs';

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

test('auto(int) expands to interior close shots', () => {
  const source = [
    HEADER,
    'R bld(rm=2,kit=1) *',
    'K @t=0 auto(int)',
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  assert.ok(result.scene.cameras.length >= 1);
  assert.ok(result.scene.cameras.every((s) => s.macro === 'auto(int)' || s.operation === 'close'));
  assert.ok(result.scene.cameras.every((s) => s.eye && s.look));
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
