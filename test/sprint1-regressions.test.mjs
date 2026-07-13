/**
 * First-sprint regression suite from the 100% delivery plan.
 * Green items prove frozen contracts; red items document remaining gaps.
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { compileMapcog, MapcogSemanticError } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';

const HEADER = 'W seed=73 u=m tod=day';
const registry = await loadRegistry();

function shellHeight(result, id = 'bld1') {
  const prim = result.scene.primitives.find((p) => p.entityId === id || p.id === id);
  assert.ok(prim, 'expected shell primitive for ' + id);
  return prim.size?.[1] ?? prim.height;
}

test('ND-001: bld()^3 means three total above-ground stories (height 9m)', () => {
  const result = compileMapcog([HEADER, 'R bld()^3 *'].join('\n'), registry);
  assert.equal(shellHeight(result), 9);
  assert.equal(result.resolutionManifest.rules[0].storiesAbove, 3);
  assert.equal(result.resolutionManifest.rules[0].storiesBelow, 0);
});

test('ND-001: bld(story=3) matches ^3 shell height', () => {
  const caret = compileMapcog([HEADER, 'R bld()^3 *'].join('\n'), registry);
  const story = compileMapcog([HEADER, 'R bld(story=3) *'].join('\n'), registry);
  assert.equal(shellHeight(caret), shellHeight(story));
});

test('ND-004: unknown rule arguments are rejected', () => {
  assert.throws(
    () => compileMapcog([HEADER, 'R bld(rm=1,foo=bar) *'].join('\n'), registry),
    (error) => error instanceof MapcogSemanticError && error.code === 'MCG310',
  );
});

test('ND-001: conflicting story= and ^ are rejected', () => {
  assert.throws(
    () => compileMapcog([HEADER, 'R bld(story=2)^3 *'].join('\n'), registry),
    (error) => error instanceof MapcogSemanticError && error.code === 'MCG310',
  );
});

test('resolution manifest exposes generated IDs without expanding canonical R lines', () => {
  const result = compileMapcog([HEADER, 'R bld(rm=2,kit=1) *'].join('\n'), registry);
  assert.equal(result.resolutionManifest.format, 'mapcog-resolution-manifest');
  assert.ok(result.resolutionManifest.entities.length >= 2);
  assert.ok(result.resolutionManifest.rules[0].generatedIds.includes('bld1'));
  assert.match(result.canonicalSource, /^R bld\(/m);
  assert.doesNotMatch(result.canonicalSource, /^P rm bld1\.rm/m);
  assert.ok(result.worldHash);
  assert.equal(result.worldHash, result.scene.stats.worldHash);
});

test('worldHash is stable across identical compiles', () => {
  const source = [HEADER, 'R bld(rm=2,kit=1) *', 'C ada @kit label="Ada"'].join('\n');
  const a = compileMapcog(source, registry);
  const b = compileMapcog(source, registry);
  assert.equal(a.worldHash, b.worldHash);
  assert.deepEqual(a.scene, b.scene);
});

test('canonical recompile preserves R rules (not expanded P lines)', () => {
  const source = [HEADER, 'R bld(rm=2,kit=1) *'].join('\n');
  const first = compileMapcog(source, registry);
  const second = compileMapcog(first.canonicalSource, registry);
  assert.match(second.canonicalSource, /^R bld\(/m);
  assert.equal(second.resolutionManifest.rules[0].code, 'bld');
});