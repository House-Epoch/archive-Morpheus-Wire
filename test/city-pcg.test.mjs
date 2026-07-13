import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import { planCity } from '../src/pcg/city.mjs';

const HEADER = 'W seed=42 u=m tod=day';
const registry = await loadRegistry();

test('city plan places all modules and builds a spanning road graph', () => {
  const plan = planCity({
    ruleId: 'city1',
    args: { hs: 6, sy: 1, pz: 1, dn: 6 },
    seed: 42,
    basePosition: [0, 0, 0],
  });
  assert.equal(plan.modules.filter((id) => id.startsWith('city.hs')).length, 6);
  assert.equal(plan.modules.filter((id) => id.startsWith('city.sy')).length, 1);
  assert.equal(plan.modules.filter((id) => id.startsWith('city.pz')).length, 1);
  assert.equal(plan.mstRoadCount, plan.modules.length - 1);
  assert.ok(plan.roads.length >= plan.mstRoadCount);
  assert.ok(plan.arterialCount >= 2, 'centroid arterials on large settlements');
  assert.equal(plan.reachable, true);
  // Every module appears in at least one MST road connection (arterials may add extras)
  const connected = new Set();
  for (const r of plan.roads) {
    for (const id of r.connects) {
      if (plan.modules.includes(id)) connected.add(id);
    }
  }
  assert.equal(connected.size, plan.modules.length);
});

test('higher density produces tighter average spacing', () => {
  const loose = planCity({ ruleId: 'c1', args: { hs: 8, dn: 2 }, seed: 7 });
  const tight = planCity({ ruleId: 'c1', args: { hs: 8, dn: 12 }, seed: 7 });
  assert.ok(tight.spacing < loose.spacing);
});

test('compiled city emits module + road entities with stable ids', () => {
  const result = compileSpatialLang([HEADER, 'R city(hs=5,sy=1,pz=1,dn=5)'].join('\n'), registry);
  const ids = Object.keys(result.scene.anchorPositions);
  assert.ok(ids.includes('city.hs1'));
  assert.ok(ids.includes('city.sy1'));
  assert.ok(ids.includes('city.pz1'));
  assert.ok(ids.some((id) => id.startsWith('city.rd')), 'roads present');
  const cityRule = result.resolutionManifest.rules.find((r) => r.code === 'city');
  assert.ok(cityRule);
  assert.equal(cityRule.reachable, true);
  assert.ok(cityRule.roads.length >= cityRule.modules.length - 1);
});

test('city plans are deterministic for the same seed', () => {
  const source = [HEADER, 'R city(hs=4,sy=1,pz=1,dn=6,seed=99)'].join('\n');
  const a = compileSpatialLang(source, registry);
  const b = compileSpatialLang(source, registry);
  assert.equal(a.worldHash, b.worldHash);
  assert.deepEqual(Object.keys(a.scene.anchorPositions).sort(), Object.keys(b.scene.anchorPositions).sort());
});

test('modules do not grossly overlap (min gap)', () => {
  const plan = planCity({ ruleId: 'city1', args: { hs: 10, sy: 2, pz: 2, dn: 8 }, seed: 3 });
  const mods = plan.entities.filter((e) => e.role === 'module');
  for (let i = 0; i < mods.length; i += 1) {
    for (let j = i + 1; j < mods.length; j += 1) {
      const a = mods[i];
      const b = mods[j];
      const minDist = (a.size[0] + b.size[0]) * 0.5 + 1.5;
      const d = Math.hypot(a.position[0] - b.position[0], a.position[2] - b.position[2]);
      assert.ok(d + 1e-6 >= minDist * 0.85, `${a.id} overlaps ${b.id}: ${d} < ${minDist}`);
    }
  }
});
