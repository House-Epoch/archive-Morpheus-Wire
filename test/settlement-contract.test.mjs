import test from 'node:test';
import assert from 'node:assert/strict';

import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';

const registry = await loadRegistry();
const HEADER = 'W seed=78123 u=m tod=day scope=region';

test('stl consumes the outer density modifier and publishes the mile context', () => {
  const compiled = compileSpatialLang([HEADER, 'R stl(pop=200) town1 dn=0'].join('\n'), registry);
  const rule = compiled.resolutionManifest.rules.find((candidate) => candidate.rootId === 'town1');
  assert.equal(rule.density, 0);
  assert.ok(rule.context.sideM >= 1609.344);
  assert.ok(rule.context.areaM2 >= 1609.344 ** 2);
});

test('settlement contracts reject unknown, conflicting, and out-of-range arguments', () => {
  for (const line of [
    'R stl(pop=200,foo=1) town1',
    'R stl(pop=200,dn=2) town1 dn=3',
    'R stl(pop=200,sy=41) town1',
    'R stl(pop=0) town1',
  ]) {
    assert.throws(
      () => compileSpatialLang([HEADER, line].join('\n'), registry),
      (error) => error?.code === 'MCG310',
      line,
    );
  }
});

test('population settlements require an explicit population while legacy city remains count-driven', () => {
  assert.throws(
    () => compileSpatialLang([HEADER, 'R stl() town1'].join('\n'), registry),
    (error) => error?.code === 'MCG310',
  );
  assert.doesNotThrow(() => compileSpatialLang([HEADER, 'R city(hs=4,pz=1,dn=2) town1'].join('\n'), registry));
});
