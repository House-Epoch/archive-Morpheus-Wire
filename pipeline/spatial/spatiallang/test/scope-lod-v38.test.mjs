import test from 'node:test';
import assert from 'node:assert/strict';

import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import { ASSEMBLY_LADDER, inferDefaultScope } from '../src/world/scope.mjs';

const registry = await loadRegistry();

test('scope ladder and default scope follow one-rung-above rule', () => {
  assert.deepEqual(ASSEMBLY_LADDER.slice(0, 4), ['arrangement', 'room', 'story', 'building']);
  assert.equal(inferDefaultScope([{ code: 'bld' }]), 'lot');
  assert.equal(inferDefaultScope([{ code: 'stl' }, { code: 'bld' }]), 'region');
  assert.equal(inferDefaultScope([]), 'room');
});

test('lazy and eager compilation are hash/canonical identical while lazy presents shells', () => {
  const source = [
    'W seed=18 u=m tod=day',
    'R bld(rm=2,kit=1,liv=1) *',
  ].join('\n');
  const eager = compileSpatialLang(source, registry, { solveMode: 'eager' });
  const lazy = compileSpatialLang(source, registry, { solveMode: 'lazy' });
  assert.equal(lazy.worldHash, eager.worldHash);
  assert.equal(lazy.canonicalSource, eager.canonicalSource);
  assert.equal(lazy.scene.lod.solveMode, 'lazy');
  assert.ok(lazy.scene.lod.deferredEntityIds.length > 0);
  assert.ok(lazy.scene.primitives.some((primitive) => primitive.visible === false));
});

test('query into an assembly triggers its lazy expansion', () => {
  const source = [
    'W seed=19 u=m tod=day',
    'R bld(rm=2) *',
    'Q dist(rm1,rm2)',
  ].join('\n');
  const lazy = compileSpatialLang(source, registry, { solveMode: 'lazy' });
  assert.deepEqual(lazy.scene.lod.focusRoots, ['bld1']);
  assert.equal(lazy.scene.lod.deferredEntityIds.length, 0);
});
