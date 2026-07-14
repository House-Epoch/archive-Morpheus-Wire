import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';

const registry = await loadRegistry();
const HEADER = 'W seed=8128 u=m tod=day scope=building';

test('heterogeneous furnishings sharing a room reference receive stable distinct slots', () => {
  const source = [
    HEADER,
    'R rom(type=off) studio1 *',
    'P sh studio1.shelf @studio1',
    'P fl studio1.lamp @studio1',
    'P wr studio1.storage @studio1',
    'P tb studio1.table @studio1',
  ].join('\n');

  const first = compileSpatialLang(source, registry);
  const second = compileSpatialLang(source, registry);
  const ids = ['studio1.shelf', 'studio1.lamp', 'studio1.storage', 'studio1.table'];
  const positions = ids.map((id) => first.scene.anchorPositions[id]);
  const room = first.scene.anchorPositions.studio1;
  const xz = positions.map((position) => position[0] + ',' + position[2]);

  assert.equal(new Set(xz).size, ids.length);
  assert.ok(positions.every(([x, , z]) => Math.abs(x - room[0]) <= 1.2 && Math.abs(z - room[2]) <= 1.2));
  assert.deepEqual(first.scene.anchorPositions, second.scene.anchorPositions);
});

test('supporting features referenced to a settlement root spread across the district', () => {
  const source = [
    'W seed=9301 u=m tod=dusk scope=region',
    'R stl(pop=40) market1',
    'P bn market1.benches @market1 n=4',
    'P lp market1.lamps @market1 n=6',
    'P cp market1.fountain @market1',
    'P fbd market1.planters @market1 n=8',
  ].join('\n');

  const result = compileSpatialLang(source, registry);
  const roots = ['market1.benches.1', 'market1.lamps.1', 'market1.fountain', 'market1.planters.1']
    .map((id) => result.scene.anchorPositions[id]);
  const xz = roots.map((position) => position[0] + ',' + position[2]);

  assert.equal(new Set(xz).size, roots.length);
  assert.ok(roots.some(([x, , z]) => Math.hypot(x, z) >= 12));
});

test('dotted arrangement IDs attach compact furniture sets to their containing room', () => {
  const source = [
    HEADER,
    'R hs(rm=1,kit=0,liv=0,bth=0,off=0) home1 *',
    'R bed() home1.rm.bedset *',
  ].join('\n');

  const result = compileSpatialLang(source, registry);
  const room = result.scene.anchorPositions['home1.rm'];
  const bed = result.scene.anchorPositions['home1.rm.bedset.bd1'];

  assert.deepEqual(result.scene.parenting.parents['home1.rm.bedset'], 'home1.rm');
  assert.deepEqual(result.scene.parenting.parents['home1.rm.bedset.bd1'], 'home1.rm.bedset');
  assert.ok(Math.hypot(bed[0] - room[0], bed[2] - room[2]) < 0.1);
});
