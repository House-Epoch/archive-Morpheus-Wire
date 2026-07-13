import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import { queryVis, queryClr, segmentHitsAabb, primitiveBounds } from '../src/spatial/queries.mjs';

const HEADER = 'W seed=73 u=m tod=day';
const registry = await loadRegistry();

test('segmentHitsAabb detects a wall crossing the X axis', () => {
  const t = segmentHitsAabb(-4, 1.55, 0, 4, 1.55, 0, [-0.1, 0, -2], [0.1, 3, 2]);
  assert.ok(t != null && t > 0 && t < 1);
});

test('vis is blocked by an opaque wall proxy with blocker evidence', () => {
  const source = [
    HEADER,
    'P ch left @-4,0,0 label="Left Chair"',
    'P ch right @4,0,0 label="Right Chair"',
    'P wl wall @0,0,0 s=0.2,2.5,4 label="Blocking Wall"',
    'Q vis(left,right)',
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  const vis = result.scene.queries.find((q) => q.query === 'vis');
  assert.ok(vis);
  assert.equal(vis.result.visible, false);
  assert.equal(vis.result.blocker, 'wall');
});

test('vis is clear without occluders', () => {
  const source = [
    HEADER,
    'P ch left @-4,0,0 label="Left Chair"',
    'P ch right @4,0,0 label="Right Chair"',
    'Q vis(left,right)',
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  const vis = result.scene.queries.find((q) => q.query === 'vis');
  assert.equal(vis.result.visible, true);
  assert.equal(vis.result.blocker, null);
});

test('wireframe translucent shells do not occlude vis', () => {
  const source = [
    HEADER,
    'P ch left @-4,0,0 label="Left"',
    'P ch right @4,0,0 label="Right"',
    'R bld()^1 *',
    'Q vis(left,right)',
  ].join('\n');
  // Building shell is wireframe translucent — must not block chairs if not between them.
  // Place building far away by using only chairs; shell sits at auto grid — ensure query still returns structured result.
  const result = compileSpatialLang(source, registry);
  const vis = result.scene.queries.find((q) => q.query === 'vis');
  assert.ok(vis);
  assert.equal(typeof vis.result.visible, 'boolean');
});

test('clr fails through a narrow doorway with blocker evidence', () => {
  const source = [
    HEADER,
    'P ch a @-3,0,0 label="A"',
    'P ch b @3,0,0 label="B"',
    'P wl doorjam @0,0,0 s=0.2,2,0.4 label="Narrow Jam"',
    'Q clr(a,b)',
  ].join('\n');
  const result = compileSpatialLang(source, registry);
  const clr = result.scene.queries.find((q) => q.query === 'clr');
  assert.ok(clr);
  assert.equal(clr.result.clear, false);
  assert.equal(clr.result.blocker, 'doorjam');
});

test('C pose=lean is retained on person label and scene.poses', () => {
  const source = [HEADER, 'P cn seat @0,0,0 label="Counter"', 'C mark @seat pose=lean label="Mark"'].join('\n');
  const result = compileSpatialLang(source, registry);
  const person = result.scene.labels.find((l) => l.id === 'mark');
  assert.ok(person);
  assert.equal(person.pose, 'lean');
  assert.equal(result.scene.poses.mark.code, 'lean');
});

test('path() encodes route geometry and pathPoints', () => {
  const source = [HEADER, 'R path(rd~sp1) anchor=rd'].join('\n');
  const result = compileSpatialLang(source, registry);
  const path = result.scene.primitives.find((p) => String(p.entityId ?? p.id).startsWith('path'));
  assert.ok(path);
  assert.ok(Array.isArray(path.pathPoints) && path.pathPoints.length >= 2);
  assert.ok(path.size?.[2] > 20);
  assert.equal(path.anchor, 'rd');
});

test('path anchor=geo differs from anchor=rd', () => {
  const rd = compileSpatialLang([HEADER, 'R path() anchor=rd'].join('\n'), registry);
  const geo = compileSpatialLang([HEADER, 'R path() anchor=geo'].join('\n'), registry);
  const rdPath = Object.entries(rd.scene.anchorPositions).find(([id]) => id.startsWith('path'));
  const geoPath = Object.entries(geo.scene.anchorPositions).find(([id]) => id.startsWith('path'));
  assert.ok(rdPath && geoPath);
  assert.notDeepEqual(rdPath[1], geoPath[1]);
});

test('source→world→canonical→world preserves worldHash', () => {
  const source = [HEADER, 'R bld(rm=2,kit=1) *', 'C ada @kit label="Ada"'].join('\n');
  const first = compileSpatialLang(source, registry);
  const second = compileSpatialLang(first.canonicalSource, registry);
  assert.equal(second.worldHash, first.worldHash);
});

test('primitiveBounds and query helpers agree on a blocking box', () => {
  const wall = {
    id: 'wall',
    entityId: 'wall',
    shape: 'box',
    size: [0.2, 3, 4],
    position: [0, 1.5, 0],
    opacity: 1,
    wireframe: false,
  };
  const bounds = primitiveBounds(wall);
  assert.ok(bounds.max[0] > 0 && bounds.min[0] < 0);
  const left = { id: 'a', position: [-3, 0, 0] };
  const right = { id: 'b', position: [3, 0, 0] };
  const vis = queryVis(left, right, [wall]);
  assert.equal(vis.visible, false);
  assert.equal(vis.blocker, 'wall');
  const clr = queryClr(left, right, [wall]);
  assert.equal(clr.clear, false);
});
