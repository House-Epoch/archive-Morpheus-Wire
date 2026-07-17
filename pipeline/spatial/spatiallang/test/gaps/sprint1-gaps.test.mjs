/**
 * Sprint-1 gap suite (originally red). Now green after spatial/pose/path work.
 * Kept under test/gaps for historical tracking; also covered by test/spatial-queries.test.mjs.
 * Run: npm run test:gaps
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { compileSpatialLang, SpatialLangSemanticError } from '../../src/mtl/compiler.mjs';
import { loadRegistry } from '../../src/registry.mjs';

const HEADER = 'W seed=73 u=m tod=day';
const registry = await loadRegistry();

test('GAP vis: opaque wall blocks line of sight with blocker evidence', () => {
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
  assert.ok(vis.result.blocker);
});

test('GAP clr: narrow doorway fails clearance with blocker evidence', () => {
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
  assert.ok(clr.result.blocker);
});

test('GAP pose: C pose=lean is retained for renderer', () => {
  const source = [HEADER, 'P cn seat @0,0,0 label="Counter"', 'C mark @seat pose=lean label="Mark"'].join('\n');
  const result = compileSpatialLang(source, registry);
  const person = result.scene.labels.find((l) => l.id === 'mark');
  assert.ok(person);
  assert.equal(person.pose ?? result.scene.anchorPoses?.mark?.code, 'lean');
});

test('GAP path: spline control points produce route geometry', () => {
  const source = [HEADER, 'R path(rd~sp1) anchor=rd'].join('\n');
  let result;
  try {
    result = compileSpatialLang(source, registry);
  } catch (error) {
    assert.ok(error instanceof SpatialLangSemanticError);
    assert.fail('path spline should compile or reject with a specific code, not soft-fail into a stub road');
  }
  const path = result.scene.primitives.find((p) => String(p.entityId ?? p.id).startsWith('path'));
  assert.ok(path);
  assert.ok(path.spline || path.pathPoints || (path.size && path.size[2] > 20));
});

test('GAP path: anchor=geo differs from anchor=rd', () => {
  const rd = compileSpatialLang([HEADER, 'R path() anchor=rd'].join('\n'), registry);
  const geo = compileSpatialLang([HEADER, 'R path() anchor=geo'].join('\n'), registry);
  const rdPath = Object.entries(rd.scene.anchorPositions).find(([id]) => id.startsWith('path'));
  const geoPath = Object.entries(geo.scene.anchorPositions).find(([id]) => id.startsWith('path'));
  assert.ok(rdPath && geoPath);
  assert.notDeepEqual(rdPath[1], geoPath[1]);
});

test('GAP round-trip: source→world→canonical→world preserves worldHash', () => {
  const source = [HEADER, 'R bld(rm=2,kit=1) *', 'C ada @kit label="Ada"'].join('\n');
  const first = compileSpatialLang(source, registry);
  const second = compileSpatialLang(first.canonicalSource, registry);
  assert.equal(second.worldHash, first.worldHash);
});
