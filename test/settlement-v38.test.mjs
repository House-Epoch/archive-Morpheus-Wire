import test from 'node:test';
import assert from 'node:assert/strict';

import {
  POP_TO_STOCK_CURVE,
  deriveSettlementStock,
  planCity,
} from '../src/pcg/city.mjs';

test('v3.8 pop-to-stock curve has the locked country/suburb/city anchors', () => {
  assert.deepEqual(
    POP_TO_STOCK_CURVE.filter((row) => [200, 5_000, 500_000].includes(row.pop)).map((row) => row.pop),
    [200, 5_000, 500_000],
  );
  const town = deriveSettlementStock(200);
  const suburb = deriveSettlementStock(5_000);
  const city = deriveSettlementStock(500_000);
  assert.ok(town.hs < suburb.hs && suburb.hs <= city.hs);
  assert.ok(town.sy <= suburb.sy && suburb.sy < city.sy);
  assert.ok(town.dn < suburb.dn && suburb.dn < city.dn);
  assert.ok(town.lotM > suburb.lotM && suburb.lotM > city.lotM);
});

test('explicit stock modifiers override only their derived columns', () => {
  const normal = deriveSettlementStock(5_000);
  const overridden = deriveSettlementStock(5_000, { hs: 3, sy: 7 });
  assert.equal(overridden.hs, 3);
  assert.equal(overridden.sy, 7);
  assert.equal(overridden.pz, normal.pz);
  assert.equal(overridden.dn, normal.dn);
});

test('named settlement root and disclosed tower are solved before generated stock', () => {
  const tower = { code: 'sy', id: 'tn1.twr1', position: [120, 0, 80], size: [10, 28, 10] };
  const a = planCity({ ruleId: 'tn1', args: { pop: 200 }, seed: 42, disclosures: [tower] });
  const b = planCity({ ruleId: 'tn1', args: { pop: 200 }, seed: 42, disclosures: [tower] });
  assert.equal(a.population, 200);
  assert.equal(a.roadTier, 'local');
  assert.ok(a.modules.includes('tn1.twr1'));
  assert.ok(a.entities.every((entity) => entity.id.startsWith('tn1.')));
  const disclosed = a.entities.find((entity) => entity.id === 'tn1.twr1');
  assert.deepEqual(disclosed.position, [120, 0, 80], 'solver must not move a disclosed fixed input');
  assert.equal(disclosed.disclosed, true);
  assert.equal(disclosed.lod, 'shell');
  assert.deepEqual(disclosed.size, [10, 28, 10]);
  assert.ok(disclosed.frontageRoadId, 'fixed disclosures still participate in the road-access graph');
  assert.ok(a.roads.some((road) => road.connects.includes('tn1.twr1')));
  assert.deepEqual(a, b, 'population solve is deterministic');
});

test('population curve drives bounded stock while preserving one square mile of sparse context', () => {
  const rural = planCity({ ruleId: 'rural1', args: { pop: 50 }, seed: 80 });
  const metro = planCity({ ruleId: 'metro1', args: { pop: 5_000_000 }, seed: 80 });

  assert.ok(rural.modules.length < metro.modules.length);
  assert.ok(rural.lotM > metro.lotM);
  assert.ok(rural.density < metro.density);
  assert.equal(rural.context.bounds.areaMi2, 1);
  assert.equal(metro.context.bounds.areaMi2, 1);
  assert.ok(rural.context.occupancy.occupiedLandFraction < 0.01);
  assert.ok(metro.context.occupancy.occupiedLandFraction < 0.01);
  assert.ok(rural.vacantLots.length > rural.lots.length);
  assert.ok(metro.network.roadCount > rural.network.roadCount);
});

test('population validation rejects non-integer and unbounded values', () => {
  for (const bad of [0, -1, 1.5, Number.MAX_SAFE_INTEGER]) {
    assert.throws(() => deriveSettlementStock(bad), (error) => error.code === 'MCG310');
  }
});
