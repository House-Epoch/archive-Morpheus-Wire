// Node unit tests for node sizing on the graph (src/sizing.ts). No browser.
// Run: node --test test/sizing.test.mjs   (from display/graph-navigator; Node >= 22.13 strips the types)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  SIZE, naturalRadius, sharedScale, fitScale, freeGaps, aspectBox, clampRatio, mediaBand, tpMediaSize, ringTarget, isTimePointNote, sizeKind,
} from '../src/sizing.ts';

const node = (type, level, sdeg) => ({ type, level, sdeg });
const cast = sdeg => node('L4.CAST', 'L4', sdeg);
const place = sdeg => node('L4.LOCATION', 'L4', sdeg);
const prop = sdeg => node('L4.PROP', 'L4', sdeg);
// Drawn radius of every node at one zoom: natural size x the shared scale its free gaps give.
const drawn = (nodes, gaps, maxR) => {
  const items = nodes.map((n, i) => ({ natural: naturalRadius(n), gap: gaps[i] }));
  const k = sharedScale(items, maxR);
  return { k, r: items.map(i => i.natural * k) };
};
const assertOrdered = (nodes, r, label) => {
  for (let i = 0; i < nodes.length; i++) for (let j = 0; j < nodes.length; j++)
    if (nodes[i].sdeg > nodes[j].sdeg) assert.ok(r[i] > r[j], `${label}: ${nodes[i].type} with ${nodes[i].sdeg} must draw larger than ${nodes[j].type} with ${nodes[j].sdeg}`);
};

test('kinds: characters, places, everything else', () => {
  assert.equal(sizeKind('L4.CAST'), 'cast');
  assert.equal(sizeKind('CHARACTER'), 'cast');
  assert.equal(sizeKind('L4.LOCATION'), 'place');
  assert.equal(sizeKind('L6.DIALOGUE'), 'other');
});

test('more connections always means a larger natural size, whatever the kind or level', () => {
  const kinds = [['L4.CAST', 'L4'], ['L4.LOCATION', 'L4'], ['L4.PROP', 'L4'], ['L1.TIME_OF_DAY', 'L1'], ['L2.THEME', 'L2'], ['L6.MOTIF', 'L6'], ['THING', 'U']];
  for (let s = 0; s < 40; s++) for (const [ta, la] of kinds) for (const [tb, lb] of kinds)
    assert.ok(naturalRadius(node(ta, la, s + 1)) > naturalRadius(node(tb, lb, s)), `${ta} ${s + 1} > ${tb} ${s}`);
});

test('equal connections: characters, then locations, then the rest; root levels before expression', () => {
  assert.ok(naturalRadius(cast(5)) > naturalRadius(place(5)));
  assert.ok(naturalRadius(place(5)) > naturalRadius(prop(5)));
  assert.ok(naturalRadius(node('L2.THEME', 'L2', 5)) > naturalRadius(node('L6.MOTIF', 'L6', 5)));
});

test('the order holds at two zoom levels, even when the most-connected node has the least free space', () => {
  // Mara (8 connections) sits at the hub with the smallest gap; Elias (5) and Ines (3) have room; a location and a prop too.
  const nodes = [cast(8), cast(5), cast(3), place(4), prop(2), node('L2.THEME', 'L2', 1)];
  const zoomedOut = drawn(nodes, [20, 60, 90, 40, 30, 25], 256);    // 14 time points in view: crowded
  const zoomedIn = drawn(nodes, [140, 400, 600, 300, 200, 180], 256); // 1 time point in view: sparse
  assertOrdered(nodes, zoomedOut.r, 'zoomed out');
  assertOrdered(nodes, zoomedIn.r, 'zoomed in');
  assert.ok(zoomedIn.k > zoomedOut.k, 'free space scales every node up together');
  assert.ok(zoomedOut.r[0] === Math.max(...zoomedOut.r) && zoomedIn.r[0] === Math.max(...zoomedIn.r), 'Mara is the largest at both zooms');
});

test('free space scales all nodes up or down together, within its limits', () => {
  const nodes = [cast(8), cast(2)];
  const tight = drawn(nodes, [1, 1], 256), open = drawn(nodes, [Infinity, Infinity], 256);
  assert.equal(tight.k, SIZE.minScale, 'a crowded view stops at the minimum scale');
  assert.equal(Math.round(open.r[0] * 2), 512, 'with nothing competing the largest node reaches a 512 px circle');
  assert.equal(open.r[0] / open.r[1], tight.r[0] / tight.r[1], 'the proportions never change');
  assert.equal(Math.round(drawn(nodes, [Infinity, Infinity], 120).r[0]), 120, 'the stage caps the largest node');
  assert.equal(sharedScale([]), 1);
});

test('growing never makes nodes overlap: the fit caps the shared scale', () => {
  // Two sized nodes 100 apart and a bubble of reach 30 beside one of them.
  const pts = [{ x: 0, y: 0, natural: 20 }, { x: 100, y: 0, natural: 30 }, { x: 0, y: 60, r: 30 }];
  const k = fitScale(pts, 6);
  assert.equal(k, (60 - 6 - 30) / 20, 'the tightest pair decides');
  assert.ok(20 * k + 30 * k + 6 <= 100 && 20 * k + 30 + 6 <= 60 + 1e-9);
  assert.equal(fitScale([{ x: 0, y: 0, r: 5 }, { x: 1, y: 0, r: 5 }]), Infinity, 'bubbles alone never limit it');
  assert.equal(fitScale([{ x: 0, y: 0, natural: 20 }, { x: 10, y: 0, natural: 20 }, { x: 500, y: 0, natural: 20 }]), (490 - 6) / 40,
    'a pair already overlapping at the minimum scale is left to collision, not used to shrink everything');
  const items = [{ natural: 20, gap: Infinity }, { natural: 30, gap: Infinity }];
  assert.equal(sharedScale(items, 256, 2), 2, 'the fit is a ceiling');
  assert.equal(sharedScale(items, 256, 0.1), SIZE.minScale, 'never below the minimum');
});

test('a location frame keeps its aspect ratio, 512 px on the long side at most', () => {
  assert.deepEqual(aspectBox(9 / 16, 512), { w: 288, h: 512 });
  assert.deepEqual(aspectBox(16 / 9, 512), { w: 512, h: 288 });
  assert.equal(clampRatio(null), 16 / 9);
  assert.equal(clampRatio(10), 2.5);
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
