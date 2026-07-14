import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang, SpatialLangSemanticError } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import { loadExecutionProfile } from '../src/profile/resource-planner.mjs';

const HEADER = 'W seed=73 u=m tod=dusk';
const registry = await loadRegistry();
const profile = loadExecutionProfile();

test('registry reflects every enumerated corrected-map catalog code', () => {
  assert.equal(registry.version, '3.8.0');
  assert.equal(registry.entries.length, 117);
  assert.equal(registry.entries.filter((entry) => entry.tier === 'primitive').length, 7);
  assert.equal(registry.entries.filter((entry) => entry.tier === 'A').length, 37);
  assert.equal(registry.entries.filter((entry) => entry.tier === 'B').length, 73);
});

test('compiles a labeled low-RAM scene with person names over every person', () => {
  const source = [
    HEADER,
    'P hs lab @0,0,0 s=10,8,4 label="Research Laboratory"',
    'P tk truck @-7,0,4 label="Utility Truck"',
    'P tr grove @8,0,-4 n=4 label="Desert Tree"',
    'C ada @-1,0,-5 label="Dr Ada Reyes"',
    'C omar @1,0,-5 label="Omar Chen"',
    'A @t=0 ada face=omar ; omar pose=idle',
    'K @t=0 orbit(lab,a=35)',
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  assert.equal(result.scene.labels.length, result.scene.stats.entities);
  assert.equal(result.scene.labels.filter((label) => label.kind === 'person').length, 2);
  assert.deepEqual(
    result.scene.labels.filter((label) => label.kind === 'person').map((label) => label.text).sort(),
    ['Dr Ada Reyes', 'Omar Chen'],
  );
  assert.ok(result.scene.labels.every((label) => label.text && label.description));
  assert.ok(result.scene.labels.find((label) => label.text === 'Dr Ada Reyes').description.includes('person'));
  assert.equal(result.validation.personLabels, 2);
  const gpu = result.scene.resourcePlan.estimates;
  assert.ok(gpu.managedGpuBytes - gpu.shadowMapBytes < 2 * 1024 * 1024);
  assert.ok(gpu.managedGpuBytes < 36 * 1024 * 1024);
  assert.equal(gpu.fixedBeautyDrawCalls, 3);
  assert.equal(gpu.beautyDrawCallsPerFrame, gpu.uniqueGeometryKeys + 3);
  assert.equal(gpu.beautyDrawCallsPerFrame + gpu.shadowDrawCallsPerFrame, gpu.drawCallsPerFrame);
  const shadowDimension = profile.render.shadowMapDefaultDimension;
  assert.equal(gpu.shadowMapColorBytes, shadowDimension * shadowDimension * 4);
  assert.equal(gpu.shadowMapDepthBytes, shadowDimension * shadowDimension * 4);
  assert.equal(gpu.shadowMapBytes, shadowDimension * shadowDimension * 8);
});

test('same source and seed compile to byte-equivalent Scene IR and canonical source', () => {
  const source = [
    HEADER,
    'R city(hs=6,sy=1,pz=1,dn=4)',
    'P tr grove @12,0,4 n=5 label="Tree"',
  ].join('\n');
  const first = compileSpatialLang(source, registry);
  const second = compileSpatialLang(source, registry);
  assert.equal(first.canonicalSource, second.canonicalSource);
  assert.deepEqual(first.scene, second.scene);
});

test('counted placements keep descriptive labels instead of bare numeric suffixes', () => {
  const result = compileSpatialLang(
    [HEADER, 'P lp center.lamps @0,0,3 n=3', 'P bc center.bikes @4,0,3 n=2'].join('\n'),
    registry,
  );
  assert.deepEqual(
    result.scene.labels.filter((label) => label.id.startsWith('center.lamps.')).map((label) => label.text),
    ['Lamp Post 1', 'Lamp Post 2', 'Lamp Post 3'],
  );
  assert.deepEqual(
    result.scene.labels.filter((label) => label.id.startsWith('center.bikes.')).map((label) => label.text),
    ['Bicycle 1', 'Bicycle 2'],
  );
});

test('building rule creates stable labeled IDs and resolves one-pass selectors', () => {
  const source = [
    HEADER,
    'R bld(rm=1,kit=1,liv=1,bth=1) *',
    'C beth @kit label="Beth Carter"',
    'C mark @kit.cn1 label="Mark Ibarra"',
    'A @t=0 beth sit=kit.ch* face=mark ; mark pose=lean on=kit.cn1',
    'K @t=0 close(beth)',
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  assert.ok(result.scene.anchorPositions['bld1.kit']);
  assert.ok(result.scene.relations.some((relation) => relation.semanticId === 'relation.actor.sitting_on'));
  assert.equal(result.scene.labels.length, result.scene.stats.entities);
});

test('people sharing one referenced anchor are deterministically separated with distinct labels', () => {
  const source = [
    HEADER,
    'P hs lab @0,0,0 label="Laboratory"',
    'C ada @lab label="Dr Ada Reyes"',
    'C omar @lab label="Omar Chen"',
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  const ada = result.scene.anchorPositions.ada;
  const omar = result.scene.anchorPositions.omar;
  assert.notDeepEqual(ada, omar);
  assert.ok(Math.hypot(ada[0] - omar[0], ada[2] - omar[2]) > 2);
  assert.deepEqual(
    result.scene.labels.filter((label) => label.kind === 'person').map((label) => label.text).sort(),
    ['Dr Ada Reyes', 'Omar Chen'],
  );
});

test('affordance validation rejects impossible relations', () => {
  const source = [
    HEADER,
    'P lp lamp @0,0,0 label="Lamp Post"',
    'C beth @1,0,0 label="Beth Carter"',
    'A @t=0 beth sit=lamp',
  ].join('\n');
  assert.throws(() => compileSpatialLang(source, registry), /does not provide SIT/);
});

test('deltas preserve tombstones and queries use compiled geometry', () => {
  const source = [
    HEADER,
    'P sp origin @0,0,0 label="Origin"',
    'P ch c1 @0,0,0 label="Chair One"',
    'P ch c2 @4,0,0 label="Chair Two"',
    'Q dist(origin,c2)',
    'D mov c2 @3,0,4',
    'D del c1',
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  assert.equal(result.scene.stats.entities, 2);
  assert.equal(result.scene.queries[0].result.meters, 5);
  assert.throws(
    () => compileSpatialLang(source + '\nD add ch c1 @0,0,0 label="Replacement"', registry),
    /tombstoned entity ID/,
  );
});

test('rejects unknown codes and executable E lines with repair diagnostics', () => {
  assert.throws(() => compileSpatialLang(HEADER + '\nP zz bad label="Bad"', registry), SpatialLangSemanticError);
  assert.throws(
    () => compileSpatialLang(HEADER + '\nE P:c9 unknown-mesh sugg=ch', registry),
    (error) => {
      assert.equal(error.code, 'MCG110');
      assert.match(error.repairLine, /^E! /);
      return true;
    },
  );
});

test('first numbered room remains addressable through its root-qualified singular alias', () => {
  const source = [
    'W seed=58321 u=m tod=dawn scope=lot',
    'R hs(rm=2,kit=1,liv=2,bth=1,off=0)^2 pavilion1 *',
    'R hs(rm=0,kit=0,liv=1,bth=0,off=0) shop1 *',
    'C meiling @pavilion1.liv face=shop1',
    'C xiaoyu @pavilion1.liv',
    'C chenwei @shop1.liv',
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  assert.ok(result.worldState.entities.some((entity) => entity.id === 'pavilion1.liv1'));
  assert.equal(result.scene.anchorPositions.meiling[0], result.scene.anchorPositions['pavilion1.liv1'][0]);
});
