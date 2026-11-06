// Node unit tests for node sizing on the graph (src/sizing.ts). No browser.
// Run: node --test test/sizing.test.mjs   (from display/graph-navigator; Node >= 22.13 strips the types)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  SIZE, baseRadius, importance, radiusRange, fitRadius, freeGaps, aspectBox, clampRatio, mediaBand, tpMediaSize, ringTarget,
  isTimePointNote, sizeKind,
} from '../src/sizing.ts';

const cast = (sdeg, extra = {}) => ({ type: 'L4.CAST', level: 'L4', sdeg, act: true, pictured: true, ...extra });
const place = (sdeg, extra = {}) => ({ type: 'L4.LOCATION', level: 'L4', sdeg, act: true, pictured: true, ...extra });
const prop = (sdeg, extra = {}) => ({ type: 'L4.PROP', level: 'L4', sdeg, act: true, pictured: false, ...extra });

test('kinds: characters, places, everything else', () => {
  assert.equal(sizeKind('L4.CAST'), 'cast');
  assert.equal(sizeKind('CHARACTER'), 'cast');
  assert.equal(sizeKind('L4.LOCATION'), 'place');
  assert.equal(sizeKind('L6.DIALOGUE'), 'other');
});

test('a character with nothing around it grows to a 512 px circle', () => {
  assert.equal(fitRadius(cast(16), Infinity) * 2, 512);
  assert.equal(fitRadius(cast(16), undefined) * 2, 512);
});

test('a crowded character is never smaller than today\'s size', () => {
  for (const sdeg of [0, 1, 4, 9, 30]) {
    const today = Math.max(baseRadius(sdeg, 'L4'), SIZE.frameMin);
    assert.ok(fitRadius(cast(sdeg), 0) >= today, `sdeg ${sdeg}`);
    assert.ok(fitRadius(cast(sdeg, { pictured: false }), 0) >= baseRadius(sdeg, 'L4'));
  }
});

test('size follows the free space: more room, larger, up to the cap', () => {
  const a = fitRadius(cast(9), 80), b = fitRadius(cast(9), 200), c = fitRadius(cast(9), 2000);
  assert.ok(a < b && b < c, `${a} < ${b} < ${c}`);
  assert.equal(c, SIZE.castMax * importance(9));
});

test('more connections means a larger character', () => {
  assert.ok(fitRadius(cast(1), Infinity) < fitRadius(cast(4), Infinity));
  assert.ok(fitRadius(cast(4), Infinity) < fitRadius(cast(9), Infinity));
});

test('in the same crowded gap, more connections still draw larger', () => {
  assert.ok(fitRadius(cast(8), 200) > fitRadius(cast(2), 200));
});

test('characters win the space over locations in the same gap', () => {
  for (const gap of [60, 150, 400]) assert.ok(fitRadius(cast(6), gap) > fitRadius(place(6), gap), `gap ${gap}`);
});

test('two neighbours sized from the same gap never overlap', () => {
  // Two characters 300 apart: each takes its share of the gap to the other's edge; the pair settles clear of each other.
  let ra = 30, rb = 30;
  for (let i = 0; i < 60; i++) {
    const g = freeGaps([{ id: 'a', x: 0, y: 0, r: ra }, { id: 'b', x: 300, y: 0, r: rb }]);
    ra = fitRadius(cast(9), g.get('a')); rb = fitRadius(cast(9), g.get('b'));
  }
  assert.ok(ra + rb < 300, `${ra} + ${rb} must stay under 300`);
  assert.ok(ra > 80, 'and still grows well past the dot');
});

test('a location frame keeps its aspect ratio, 512 px on the long side at most', () => {
  const r = fitRadius(place(16), Infinity);
  assert.equal(r * 2, 512);
  assert.deepEqual(aspectBox(9 / 16, r * 2), { w: 288, h: 512 });
  assert.deepEqual(aspectBox(16 / 9, r * 2), { w: 512, h: 288 });
  assert.equal(clampRatio(null), 16 / 9);
  assert.equal(clampRatio(10), 2.5);
});

test('size scales by hierarchy level: root levels draw larger than expression', () => {
  assert.ok(baseRadius(4, 'L1') > baseRadius(4, 'L4'));
  assert.ok(baseRadius(4, 'L4') > baseRadius(4, 'L6'));
  assert.ok(fitRadius(prop(4, { type: 'L2.THEME', level: 'L2' }), Infinity) > fitRadius(prop(4, { type: 'L6.MOTIF', level: 'L6' }), Infinity));
});

test('plain dots grow a little with room, never to picture size', () => {
  const r = fitRadius(prop(9), Infinity);
  assert.ok(r > baseRadius(9, 'L4') && r <= SIZE.dotMax * 1.1);
  assert.ok(fitRadius(cast(9, { pictured: false }), Infinity) <= SIZE.dotMax * 1.1);
});

test('out of scope nodes keep the faint dot', () => {
  assert.deepEqual(radiusRange(cast(9, { act: false })), { min: 2.6, max: 2.6 });
});

test('the stage caps the largest size, never below the smallest', () => {
  assert.equal(radiusRange(cast(16), 120).max, 120);
  assert.equal(radiusRange(cast(16), 5).max, radiusRange(cast(16), 5).min);
});

test('free gaps: distance to the nearest other edge', () => {
  const g = freeGaps([{ id: 'a', x: 0, y: 0, r: 10 }, { id: 'b', x: 100, y: 0, r: 30 }, { id: 'c', x: 0, y: 500, r: 5 }]);
  assert.equal(g.get('a'), 70);
  assert.equal(g.get('b'), 90);
  assert.equal(g.get('c'), Math.hypot(100, 500) - 30, 'the nearest edge, not the nearest centre');
  assert.equal(freeGaps([{ id: 'solo', x: 0, y: 0, r: 4 }]).get('solo'), Infinity);
});

test('time point media: native aspect ratio, as wide as its slot, up to 1K', () => {
  const wide = tpMediaSize(16 / 9, 2000, 2000);
  assert.equal(wide.w, 1024);
  assert.equal(Math.round(wide.h), 576);
  const tall = tpMediaSize(9 / 16, 2000, 2000);
  assert.equal(tall.h, 1024);
  assert.equal(tall.w, 576);
});

test('time point media scales with the zoom: fewer time points in view, larger', () => {
  const W = 1200, band = 300;
  const one = tpMediaSize(16 / 9, W / 1, band), four = tpMediaSize(16 / 9, W / 4, band), twelve = tpMediaSize(16 / 9, W / 12, band);
  assert.ok(one.w > four.w && four.w > twelve.w, `${one.w} > ${four.w} > ${twelve.w}`);
  assert.ok(four.w <= W / 4 - 14 + 1e-9, 'neighbouring time points never collide');
  assert.ok(one.h <= band + 1e-9, 'never taller than the band');
});

test('time point media is never smaller than today\'s thumbnail', () => {
  const s = tpMediaSize(16 / 9, 30, 10);
  assert.ok(s.w >= 22);
});

test('the media band shrinks as the graph above gets crowded', () => {
  assert.ok(mediaBand(800, 5) > mediaBand(800, 60));
  assert.ok(mediaBand(800, 0) <= 800 * 0.45 + 1e-9);
  assert.ok(mediaBand(800, 10000) >= 800 * 0.25);
});

test('neighbours of a selected node gather around it, not into it', () => {
  const sel = { x: 400, y: 300, r: 120 };
  const t = ringTarget(sel, { x: 700, y: 300, r: 20 });
  assert.deepEqual(t, { x: 400 + 120 + 20 + 18, y: 300 });
  const inside = ringTarget(sel, { x: 410, y: 300, r: 20 });
  assert.ok(Math.hypot(inside.x - sel.x, inside.y - sel.y) >= sel.r + 20, 'a neighbour inside the node is pushed out to the ring');
  const same = ringTarget(sel, { x: 400, y: 300, r: 10 });
  assert.ok(Number.isFinite(same.x) && Number.isFinite(same.y));
});

test('time point notes are always hidden', () => {
  assert.equal(isTimePointNote({ type: 'L6.TP_NOTE', label: 'x' }), true);
  assert.equal(isTimePointNote({ type: 'time_point_note', label: 'x' }), true);
  assert.equal(isTimePointNote({ type: 'NOTE', label: 'x' }), true);
  assert.equal(isTimePointNote({ type: 'L6.ANY', label: 'Time point 12 notes' }), true);
  assert.equal(isTimePointNote({ type: 'L4.CAST', label: 'Notes Hargrove' }), false);
  assert.equal(isTimePointNote({ type: 'L4.PROP', label: 'Notebook' }), false);
});
