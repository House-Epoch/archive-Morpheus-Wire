import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang, SpatialLangSemanticError } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import {
  assertResourcePlan,
  estimatePrimitiveTriangles,
  geometryClassForPrimitive,
  geometryMaterialKey,
  loadExecutionProfile,
  planResources,
  primitiveCastsShadow,
} from '../src/profile/resource-planner.mjs';

const HEADER = 'W seed=1 u=m tod=day';
const registry = await loadRegistry();
const profile = loadExecutionProfile();

function tinyProfile(overrides = {}) {
  return {
    ...profile,
    id: 'spatiallang.web.test',
    version: '0.0-test',
    budgets: {
      ...profile.budgets,
      ...overrides,
    },
  };
}

test('profile loads with hard budget keys', () => {
  assert.equal(profile.id, 'spatiallang.web.lowram');
  assert.ok(profile.budgets.sourceBytes > 0);
  assert.ok(profile.budgets.expandedNodes > 0);
  assert.ok(profile.budgets.drawCallsPerFrame > 0);
  assert.ok(profile.budgets.residentTriangles > 0);
  assert.equal(profile.budgets.devicePixelRatio, 1.5);
  assert.equal(profile.render.maxDevicePixelRatio, 1.5);
  assert.equal(profile.render.shadowsDefault, 'single-directional');
  assert.equal(profile.render.shadowMapDefaultDimension, 512);
  assert.ok(profile.degradationOrder.includes('fail'));
});

test('triangle estimates are positive per shape', () => {
  assert.equal(estimatePrimitiveTriangles({ shape: 'box' }), 12);
  assert.ok(estimatePrimitiveTriangles({ shape: 'sphere' }) > 12);
  assert.ok(estimatePrimitiveTriangles({ shape: 'cylinder' }) > 0);
  assert.equal(estimatePrimitiveTriangles({ shape: 'sphere', segments: 12 }), 192);
  assert.equal(estimatePrimitiveTriangles({ shape: 'cylinder', segments: 10 }), 40);
  assert.equal(estimatePrimitiveTriangles({ shape: 'cone', segments: 6 }), 12);
});

test('planResources ok for empty/minimal scene under default profile', () => {
  const plan = planResources({
    sourceBytes: 32,
    astNodes: 1,
    entities: 1,
    labels: 1,
    people: 0,
    primitives: [{ shape: 'box', size: [1, 1, 1], color: '#fff', opacity: 1 }],
    frames: [],
    cameras: [],
    relations: [],
    profile,
  });
  assert.equal(plan.ok, true);
  assert.equal(plan.violations.length, 0);
  assert.ok(plan.estimates.managedGpuBytes > 0);
});

test('budget boundary: at limit is ok, one over fails', () => {
  const limit = 10;
  const at = planResources({
    sourceBytes: 10,
    astNodes: 1,
    entities: 1,
    labels: 1,
    people: 0,
    primitives: [{ shape: 'box', size: [1, 1, 1], color: '#fff', opacity: 1 }],
    profile: tinyProfile({ sourceBytes: limit }),
  });
  assert.equal(at.ok, true);

  const over = planResources({
    sourceBytes: 11,
    astNodes: 1,
    entities: 1,
    labels: 1,
    people: 0,
    primitives: [{ shape: 'box', size: [1, 1, 1], color: '#fff', opacity: 1 }],
    profile: tinyProfile({ sourceBytes: limit }),
  });
  assert.equal(over.ok, false);
  assert.equal(over.violations[0].budget, 'sourceBytes');
  assert.equal(over.violations[0].used, 11);
  assert.equal(over.violations[0].limit, 10);
  assert.equal(over.violations[0].code, 'MCG401');
});

test('assertResourcePlan throws with MCG402 for entity overflow', () => {
  const plan = planResources({
    sourceBytes: 20,
    astNodes: 2,
    entities: 5,
    labels: 5,
    people: 0,
    primitives: Array.from({ length: 5 }, () => ({ shape: 'box', size: [1, 1, 1], color: '#fff', opacity: 1 })),
    profile: tinyProfile({ expandedNodes: 4 }),
  });
  assert.equal(plan.ok, false);
  assert.throws(
    () =>
      assertResourcePlan(plan, (message, code) => {
        const err = new SpatialLangSemanticError(message, code);
        throw err;
      }),
    (error) => error instanceof SpatialLangSemanticError && error.code === 'MCG402',
  );
});

test('compileSpatialLang emits resourcePlan on success', () => {
  const result = compileSpatialLang([HEADER, 'P ch c1 @0,0,0 label="Chair"'].join('\n'), registry);
  assert.ok(result.resourcePlan);
  assert.equal(result.resourcePlan.ok, true);
  assert.match(result.validation.profile, /spatiallang\.web\.lowram/);
  assert.equal(result.validation.resourceOk, true);
  assert.ok(result.scene.resourcePlan.estimates.entities >= 1);
  assert.ok(result.diagnostics.some((d) => d.code === 'MCG-PROFILE'));
});

test('compileSpatialLang rejects over-budget source before expansion', () => {
  const tiny = tinyProfile({ sourceBytes: 40 });
  const source = [HEADER, 'P ch c1 @0,0,0 label="Chair With A Very Long Label That Pads Bytes"'].join('\n');
  assert.ok(Buffer.byteLength(source, 'utf8') > 40);
  assert.throws(
    () => compileSpatialLang(source, registry, { profile: tiny }),
    (error) => error instanceof SpatialLangSemanticError && error.code === 'MCG401',
  );
});

test('compileSpatialLang rejects over-budget entity expansion', () => {
  // Force a tiny expandedNodes budget so even a small city fails planning.
  const tiny = tinyProfile({ expandedNodes: 3, labels: 3 });
  assert.throws(
    () => compileSpatialLang([HEADER, 'R city(hs=6,sy=1,pz=1,dn=4)'].join('\n'), registry, { profile: tiny }),
    (error) => error instanceof SpatialLangSemanticError && (error.code === 'MCG402' || error.code === 'MCG401'),
  );
});

test('differently sized primitives share unit geometry and draw-call groups', () => {
  const prims = [];
  for (let i = 0; i < 5; i += 1) {
    prims.push({
      shape: 'box',
      size: [1, 1, 1 + i * 0.1],
      color: '#abcdef',
      opacity: 1,
      wireframe: false,
    });
  }
  const plan = planResources({
    sourceBytes: 100,
    astNodes: 5,
    entities: 5,
    labels: 5,
    people: 0,
    primitives: prims,
    profile: tinyProfile({ drawCallsPerFrame: 5, expandedNodes: 100 }),
  });
  assert.equal(geometryClassForPrimitive(prims[0]), 'box');
  assert.equal(geometryMaterialKey(prims[0]), geometryMaterialKey(prims[4]));
  assert.equal(primitiveCastsShadow(prims[0]), true);
  assert.equal(plan.estimates.uniqueGeometryKeys, 1);
  assert.equal(plan.estimates.fixedBeautyDrawCalls, 3);
  assert.equal(plan.estimates.beautyDrawCallsPerFrame, 4);
  assert.equal(plan.estimates.shadowDrawCallsPerFrame, 1);
  assert.equal(plan.estimates.drawCallsPerFrame, 5);
  const shadowDimension = profile.render.shadowMapDefaultDimension;
  assert.equal(plan.estimates.shadowMapColorBytes, shadowDimension * shadowDimension * 4);
  assert.equal(plan.estimates.shadowMapDepthBytes, shadowDimension * shadowDimension * 4);
  assert.equal(plan.estimates.shadowMapBytes, shadowDimension * shadowDimension * 8);
  assert.equal(plan.ok, true);
});

test('draw-call budget still fails when unique material groups exceed limit', () => {
  const colors = ['#abcdef', '#bcdefa', '#cdefab', '#defabc', '#efabcd'];
  const prims = Array.from({ length: 5 }, (_, index) => ({
    shape: 'box',
    size: [1 + index, 1, 1],
    color: colors[index],
    opacity: 1,
    wireframe: false,
  }));
  const plan = planResources({
    sourceBytes: 100,
    astNodes: 5,
    entities: 5,
    labels: 5,
    people: 0,
    primitives: prims,
    profile: tinyProfile({ drawCallsPerFrame: 3, expandedNodes: 100 }),
  });
  assert.equal(plan.estimates.fixedBeautyDrawCalls, 3);
  assert.equal(plan.estimates.beautyDrawCallsPerFrame, 8);
  assert.equal(plan.estimates.shadowDrawCallsPerFrame, 5);
  assert.equal(plan.estimates.drawCallsPerFrame, 13);
  assert.equal(plan.ok, false);
  assert.ok(plan.violations.some((v) => v.budget === 'drawCallsPerFrame'));
});

test('vehicle material class splits draw-call groups like the browser renderer', () => {
  const shared = {
    shape: 'box',
    size: [2, 1, 4],
    color: '#334455',
    opacity: 1,
    wireframe: false,
  };
  const plan = planResources({
    sourceBytes: 80,
    astNodes: 2,
    entities: 2,
    labels: 2,
    people: 0,
    primitives: [
      { ...shared, semanticId: 'mesh.prop.crate' },
      { ...shared, semanticId: 'mesh.vehicle.car' },
    ],
    profile: tinyProfile({ drawCallsPerFrame: 1, expandedNodes: 100 }),
  });
  assert.equal(plan.estimates.fixedBeautyDrawCalls, 3);
  assert.equal(plan.estimates.beautyDrawCallsPerFrame, 5);
  assert.equal(plan.estimates.shadowDrawCallsPerFrame, 2);
  assert.equal(plan.estimates.drawCallsPerFrame, 7);
  assert.equal(plan.ok, false);
  assert.ok(plan.violations.some((v) => v.budget === 'drawCallsPerFrame'));
});

test('riggedActors budget boundary for people', () => {
  const people = Array.from({ length: 3 }, (_, i) => ({
    shape: 'box',
    size: [0.5, 1.8, 0.4],
    color: '#f00',
    opacity: 1,
  }));
  const at = planResources({
    sourceBytes: 50,
    astNodes: 4,
    entities: 3,
    labels: 3,
    people: 3,
    primitives: people,
    profile: tinyProfile({ riggedActors: 3, expandedNodes: 100 }),
  });
  assert.equal(at.ok, true);
  const over = planResources({
    sourceBytes: 50,
    astNodes: 5,
    entities: 4,
    labels: 4,
    people: 4,
    primitives: people.concat(people[0]),
    profile: tinyProfile({ riggedActors: 3, expandedNodes: 100 }),
  });
  assert.equal(over.ok, false);
  assert.ok(over.violations.some((v) => v.budget === 'riggedActors'));
});

test('named cast can spend more geometry than extras without leaving the low-RAM profile', () => {
  const namedSource = [
    HEADER,
    ...Array.from({ length: 12 }, (_, index) => {
      const column = index % 4;
      const row = Math.floor(index / 4);
      return `C cast${index + 1} @${column * 2},0,${row * 2} label="Cast ${index + 1}"`;
    }),
  ].join('\n');
  const named = compileSpatialLang(namedSource, registry);
  const extras = compileSpatialLang([HEADER, 'X 12 @0,0,0'].join('\n'), registry);
  const namedParts = named.scene.primitives.filter(({ semanticId }) => semanticId === 'actor.person.key_cast');
  const extraParts = extras.scene.primitives.filter(({ semanticId }) => semanticId === 'actor.person.extra');

  assert.equal(named.scene.stats.people, 12);
  assert.equal(extras.scene.stats.people, 12);
  assert.ok(namedParts.length > extraParts.length, 'named cast should receive the richer body mesh');
  assert.ok(
    named.resourcePlan.estimates.residentTriangles > extras.resourcePlan.estimates.residentTriangles,
    'the resource plan must account for the named-cast fidelity premium',
  );
  assert.equal(named.resourcePlan.ok, true);
  assert.ok(named.resourcePlan.estimates.drawCallsPerFrame <= profile.budgets.drawCallsPerFrame);
  assert.ok(named.resourcePlan.estimates.residentTriangles <= profile.budgets.residentTriangles);
});

test('normal demo scenes stay under production low-RAM budgets', () => {
  const source = [
    HEADER,
    'R bld(rm=4,kit=1,liv=1,bath=auto)^2 *',
    'R city(hs=6,sy=1,pz=1,dn=5)',
    'C ada @kit label="Ada"',
    'K @t=0 auto(ext)',
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  assert.equal(result.resourcePlan.ok, true);
  assert.ok(result.resourcePlan.estimates.entities < profile.budgets.expandedNodes);
  assert.ok(result.resourcePlan.estimates.drawCallsPerFrame <= profile.budgets.drawCallsPerFrame);
  assert.ok(result.resourcePlan.estimates.residentTriangles <= profile.budgets.residentTriangles);
});
