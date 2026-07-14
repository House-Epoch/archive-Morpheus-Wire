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

test('stl accepts the published background fabric and morphology controls', () => {
  const compiled = compileSpatialLang(
    [HEADER, 'R stl(pop=7200,dn=7,fill=2,morph=suburban) town1'].join('\n'),
    registry,
  );
  const rule = compiled.resolutionManifest.rules.find((candidate) => candidate.rootId === 'town1');
  assert.equal(rule.args.fill, 2);
  assert.equal(rule.args.morph, 'suburban');
  assert.equal(rule.roadPattern, 'suburban-organic');
  assert.ok(rule.occupancy.districtFillTarget > 0);
});

test('nested keyed building assemblies become road-cleared settlement disclosures', () => {
  const compiled = compileSpatialLang([
    HEADER,
    'R stl(pop=650,dn=3,fill=0,morph=suburban) context1',
    'R hs(rm=1,kit=1,liv=1,bth=1)^2 context1.home1 *',
  ].join('\n'), registry);
  const settlement = compiled.resolutionManifest.rules.find((candidate) => candidate.rootId === 'context1');
  const building = compiled.resolutionManifest.rules.find((candidate) => candidate.rootId === 'context1.home1');
  const position = compiled.scene.anchorPositions['context1.home1'];
  assert.deepEqual(settlement.disclosures, ['context1.home1']);
  assert.ok(position);
  for (const road of settlement.roads) {
    const [start, end] = road.pathPoints;
    const dx = end[0] - start[0];
    const dz = end[2] - start[2];
    const denominator = dx * dx + dz * dz;
    const t = denominator <= 1e-9
      ? 0
      : Math.max(0, Math.min(1, ((position[0] - start[0]) * dx + (position[2] - start[2]) * dz) / denominator));
    const centerlineDistance = Math.hypot(
      position[0] - (start[0] + dx * t),
      position[2] - (start[2] + dz * t),
    );
    const required = road.width / 2 + Math.min(building.shellSize[0], building.shellSize[2]) / 2 + 3;
    assert.ok(centerlineDistance + 1e-6 >= required, `${road.id} crosses the keyed building`);
  }
  const canonical = compileSpatialLang(compiled.canonicalSource, registry);
  assert.equal(canonical.worldHash, compiled.worldHash);
  assert.deepEqual(canonical.scene.anchorPositions.context1, compiled.scene.anchorPositions.context1);
  assert.deepEqual(canonical.scene.anchorPositions['context1.home1'], compiled.scene.anchorPositions['context1.home1']);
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
