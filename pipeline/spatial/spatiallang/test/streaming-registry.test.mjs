import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import { loadExecutionProfile } from '../src/profile/resource-planner.mjs';
import {
  ByteBudgetedLru,
  SpatialCellStreamer,
  cellCoords,
  cellKey,
  cellsInRing,
  estimateDecodedCellBytes,
  partitionIntoCells,
  planStreamingFromScene,
} from '../src/profile/streaming.mjs';

const HEADER = 'W seed=3 u=m tod=day';
const registry = await loadRegistry();

test('cellKey and cellsInRing match profile cell size defaults', () => {
  const profile = loadExecutionProfile();
  const size = profile.streaming.spatialCellSizeM;
  assert.equal(size, 32);
  assert.equal(cellKey(0, 0, size), '0,0');
  assert.equal(cellKey(31.9, 0, size), '0,0');
  assert.equal(cellKey(32, 0, size), '1,0');
  assert.equal(cellKey(-0.1, -0.1, size), '-1,-1');
  assert.deepEqual(cellCoords(64, 96, size), { cx: 2, cz: 3 });
  assert.equal(cellsInRing(0, 0, 0).length, 1);
  assert.equal(cellsInRing(0, 0, 1).length, 9);
  assert.equal(cellsInRing(0, 0, 2).length, 25);
  assert.ok(cellsInRing(5, 5, 1).includes('5,5'));
  assert.ok(cellsInRing(5, 5, 1).includes('4,4'));
  assert.ok(cellsInRing(5, 5, 1).includes('6,6'));
});

test('partitionIntoCells groups by XZ', () => {
  const items = [
    { id: 'a', x: 1, z: 1 },
    { id: 'b', x: 40, z: 1 },
    { id: 'c', x: 41, z: 1 },
  ];
  const map = partitionIntoCells(items, (i) => ({ x: i.x, z: i.z }), { cellSizeM: 32 });
  assert.equal(map.get('0,0').length, 1);
  assert.equal(map.get('1,0').length, 2);
});

test('ByteBudgetedLru evicts least-recently-used under byte budget', () => {
  const lru = new ByteBudgetedLru({ maxBytes: 1000 });
  assert.equal(lru.set('a', { n: 1 }, 400).ok, true);
  assert.equal(lru.set('b', { n: 2 }, 400).ok, true);
  lru.get('a'); // touch a so b is LRU
  const third = lru.set('c', { n: 3 }, 400);
  assert.equal(third.ok, true);
  assert.ok(third.evicted.includes('b'));
  assert.equal(lru.has('b'), false);
  assert.equal(lru.has('a'), true);
  assert.equal(lru.has('c'), true);
  assert.ok(lru.totalBytes <= 1000);
  assert.ok(lru.evictions >= 1);
});

test('ByteBudgetedLru rejects payloads larger than maxBytes', () => {
  const lru = new ByteBudgetedLru({ maxBytes: 100 });
  const r = lru.set('huge', {}, 101);
  assert.equal(r.ok, false);
  assert.equal(lru.has('huge'), false);
});

test('SpatialCellStreamer loads neighbor ring and reports active items', () => {
  const streamer = new SpatialCellStreamer({
    cellSizeM: 32,
    neighborRing: 1,
    cpuAssetCacheBytes: 50_000,
  });
  const items = [];
  for (let x = 0; x <= 96; x += 16) {
    for (let z = 0; z <= 96; z += 16) {
      items.push({ id: `${x},${z}`, position: [x, 0, z] });
    }
  }
  const index = streamer.loadItems(items);
  assert.ok(index.cellCount >= 4);
  const focus = streamer.setFocus(0, 0);
  assert.equal(focus.active.length, 9);
  assert.ok(focus.active.includes('0,0'));
  const active = streamer.getActiveItems();
  assert.ok(active.length > 0);
  assert.ok(active.every((it) => {
    const [x, , z] = it.position;
    // ring 1 around (0,0) covers cells -1..1 → world roughly -32..64
    return x >= -32 && x < 64 && z >= -32 && z < 64;
  }));
  const stats = streamer.stats();
  assert.equal(stats.activeCells, 9);
  assert.ok(stats.residentCells >= 1);
});

test('SpatialCellStreamer LRU drops far cells when budget tight', () => {
  const streamer = new SpatialCellStreamer({
    cellSizeM: 32,
    neighborRing: 0, // only focus cell
    cpuAssetCacheBytes: estimateDecodedCellBytes([{}]) * 2 + 10,
  });
  const items = [
    { id: 'c0', position: [0, 0, 0] },
    { id: 'c1', position: [64, 0, 0] },
    { id: 'c2', position: [128, 0, 0] },
  ];
  streamer.loadItems(items);
  streamer.setFocus(0, 0);
  assert.equal(streamer.isResident('0,0'), true);
  streamer.setFocus(64, 0);
  assert.equal(streamer.isResident('2,0'), true);
  streamer.setFocus(128, 0);
  assert.equal(streamer.isResident('4,0'), true);
  // With tiny budget, not all three history cells remain resident.
  const residents = streamer.cache.keys().length;
  assert.ok(residents <= 2);
  assert.ok(streamer.stats().evictions >= 1);
});

test('timeline look-ahead keys follow samples in horizon', () => {
  const streamer = new SpatialCellStreamer({ cellSizeM: 32, timelineLookAheadS: 5 });
  const keys = streamer.keysForTimeline(
    [
      { x: 0, z: 0, t: 0 },
      { x: 40, z: 0, t: 2 },
      { x: 100, z: 0, t: 10 }, // outside horizon from now=0
    ],
    0,
  );
  assert.deepEqual(keys, ['0,0', '1,0']);
});

test('planStreamingFromScene indexes compiled primitives', () => {
  const result = compileSpatialLang(
    [HEADER, 'R bld(rm=2) *', 'P ch c1 @80,0,80 label="C"'].join('\n'),
    registry,
  );
  const plan = planStreamingFromScene(result.scene);
  assert.ok(plan.cellCount >= 1);
  assert.equal(plan.eviction, 'byte-budgeted-lru');
  assert.equal(plan.cellSizeM, 32);
  const total = plan.cells.reduce((s, c) => s + c.count, 0);
  assert.equal(total, result.scene.primitives.length);
});

test('every registry object code places and compiles (MCG-REG-PLACE-ALL-CODES)', () => {
  assert.equal(registry.entries.length, 117);
  const failures = [];
  let i = 0;
  for (const entry of registry.entries) {
    i += 1;
    const src = [
      HEADER,
      `P ${entry.code} e${i} @${i % 20},0,${Math.floor(i / 20)} label="n${i}"`,
    ].join('\n');
    try {
      const r = compileSpatialLang(src, registry);
      if (!r.scene?.primitives?.length) {
        failures.push({ code: entry.code, reason: 'no primitives' });
      }
    } catch (err) {
      failures.push({ code: entry.code, reason: err.message || String(err) });
    }
  }
  assert.deepEqual(failures, []);
});
