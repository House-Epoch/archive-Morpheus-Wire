// Node unit tests for node sizing on the graph (src/sizing.ts). No browser.
// Run: node --test test/sizing.test.mjs   (from display/graph-navigator; Node >= 22.13 strips the types)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  SIZE, TIERS, TIER_BAND, naturalRadius, drawnRadius, dialogueSize, tierOf, tierRank, isExtra, EXTRA_SHARE, areaBox, frameBox, renderedSize,
  areaScale, rowScale, sharedScale, fitScale, freeGaps, aspectBox, clampRatio, mediaBand, tpMediaSize, ringTarget, isTimePointNote,
} from '../src/sizing.ts';
import { bubbleBox } from '../src/dialogue.ts';

const node = (type, connections, extra = false) => ({ type, connections, extra });
const cast = c => node('L4.CAST', c);
// Drawn radius of every node at one zoom: natural size x the shared scale its free gaps give.
const drawn = (nodes, gaps, maxR) => {
  const items = nodes.map((n, i) => ({ natural: naturalRadius(n), gap: gaps[i] }));
  const k = sharedScale(items, maxR);
  return { k, r: items.map(i => i.natural * k) };
};

// One node of each kind as the navigator draws it, at shared scale `k`: its rendered size (the radius of a circle of its area).
// Characters and dots are circles; a location is a picture frame of its aspect ratio; a line of dialogue is a bubble card.
const KINDS = [
  ['character', 'L4.CAST', false], ['extra', 'L4.CAST', true], ['dialogue', 'L6.DIALOGUE', false], ['location', 'L4.LOCATION', false],
  ['action', 'L6.ACTION', false], ['prop', 'L4.PROP', false], ['other', 'L2.THEME', false], ['wardrobe', 'L6.WARDROBE', false],
];
const rendered = (type, extra, connections, k, ctx) => {
  const r = drawnRadius(naturalRadius(node(type, connections, extra)), k);
  if (/DIALOGUE/.test(type)) return renderedSize(bubbleBox(dialogueSize(naturalRadius(node(type, connections)), k, ctx.want, ctx.smallest)));
  if (/LOCATION/.test(type)) return renderedSize(frameBox(ctx.ratio, r));
  return r;
};

test('tiers, lowest first: other, prop, action, location, dialogue, character', () => {
  assert.deepEqual(TIERS, ['other', 'prop', 'action', 'location', 'dialogue', 'character']);
  assert.equal(tierOf('L4.CAST'), 'character');
  assert.equal(tierOf('CHARACTER'), 'character');
  assert.equal(tierOf('L6.DIALOGUE'), 'dialogue');
  assert.equal(tierOf('L4.LOCATION'), 'location');
  assert.equal(tierOf('L2.SETTING'), 'location');
  assert.equal(tierOf('L6.ACTION'), 'action');
  assert.equal(tierOf('L4.PROP'), 'prop');
  for (const t of ['L6.WARDROBE', 'L2.THEME', 'L1.TIME_OF_DAY', 'L5.BEAT', 'THING']) assert.equal(tierOf(t), 'other', t);
  for (let i = 1; i < TIERS.length; i++) assert.ok(TIER_BAND[TIERS[i - 1]][1] <= TIER_BAND[TIERS[i]][0], `${TIERS[i - 1]} band ends at or below ${TIERS[i]}`);
});

test('extras: under 5% of the story\'s time points; exactly 5% is main cast', () => {
  assert.equal(EXTRA_SHARE, 0.05);
  assert.equal(isExtra(5, 100), false, 'exactly 5% is main cast');
  assert.equal(isExtra(4, 100), true, 'just under 5% is an extra');
  assert.equal(isExtra(1, 20), false, 'exactly 5% of 20');
  assert.equal(isExtra(0, 20), true);
  // Julie's opening: 61 time points, 5% = 3.05, so 3 or fewer is an extra.
  assert.equal(isExtra(3, 61), true);
  assert.equal(isExtra(4, 61), false);
  assert.equal(isExtra(1, 0), false, 'no time points: nobody is an extra');
  assert.equal(tierOf('L4.CAST', true), 'action', 'an extra draws at the action tier, below locations');
  assert.ok(tierRank('L4.CAST', true) < tierRank('L4.LOCATION'));
});

test('for any two kinds, the higher tier is never smaller than the lower, at every zoom, whatever their connections', () => {
  const rank = (type, extra) => tierRank(type, extra);
  for (const k of [SIZE.minScale, 0.3, 0.45, 0.6, 1, 1.28]) for (const ratio of [9 / 16, 1, 16 / 9, 2.5]) for (const want of [0, 20, 60, 200]) {
    // The navigator caps a bubble at the smallest main-cast character in view; the worst case is a character with no connections.
    const ctx = { ratio, want, smallest: drawnRadius(naturalRadius(cast(0)), k) };
    for (const [, ta, xa] of KINDS) for (const [, tb, xb] of KINDS) {
      if (rank(ta, xa) <= rank(tb, xb)) continue;
      for (const ca of [0, 1, 3, 10]) for (const cb of [0, 5, 40, 500]) {
        const a = rendered(ta, xa, ca, k, ctx), b = rendered(tb, xb, cb, k, ctx);
        assert.ok(a >= b - 1e-9, `${ta}${xa ? ' (extra)' : ''} with ${ca} (${a.toFixed(2)}) >= ${tb}${xb ? ' (extra)' : ''} with ${cb} (${b.toFixed(2)}) at scale ${k}`);
      }
    }
  }
});

test('within a tier, more connections is larger, at every zoom', () => {
  for (const [, type, extra] of KINDS) for (const k of [SIZE.minScale, 0.45, 1]) for (let c = 0; c < 300; c++)
    assert.ok(drawnRadius(naturalRadius(node(type, c + 1, extra)), k) > drawnRadius(naturalRadius(node(type, c, extra)), k), `${type} ${c + 1} > ${c}`);
});

test('within-tier spread: the lead is clearly larger than a one-scene walk-on at every zoom', () => {
  // Julie: Evan Mercer has 138 connections; Officer Reed, the least-connected main cast, 20.
  for (const k of [SIZE.minScale, 0.4, 0.6, 1]) {
    const ratio = drawnRadius(naturalRadius(cast(138)), k) / drawnRadius(naturalRadius(cast(20)), k);
    assert.ok(ratio >= 1.4, `lead / walk-on = ${ratio.toFixed(2)} at scale ${k}`);
  }
});

test('the main cast is the largest in view: an extra is smaller than any location', () => {
  for (const k of [SIZE.minScale, 0.6, 1]) {
    const extra = drawnRadius(naturalRadius(node('L4.CAST', 500, true)), k), place = drawnRadius(naturalRadius(node('L4.LOCATION', 0)), k);
    assert.ok(extra <= place, `extra ${extra} <= location ${place}`);
  }
});

test('a bubble fills its slot but stays between its tier and the smallest character', () => {
  const nat = naturalRadius(node('L6.DIALOGUE', 3)), k = 0.4, base = drawnRadius(nat, k);
  assert.equal(dialogueSize(nat, k, 0, 100), base, 'never under its tier size');
  assert.equal(dialogueSize(nat, k, 60, 100), 60, 'grows to fill its slot');
  assert.equal(dialogueSize(nat, k, 500, 100), 100, 'never past the smallest character');
  assert.equal(dialogueSize(nat, k, 500, 1), base, 'the tier floor wins over a tiny cap');
});

test('area sizes: a box has the rendered size it was made for; a location frame stays under 512 px', () => {
  for (const ratio of [0.5, 1, 4]) assert.ok(Math.abs(renderedSize(areaBox(ratio, 30)) - 30) < 1e-9);
  assert.equal(renderedSize({ r: 7 }), 7);
  const big = frameBox(16 / 9, 400);
  assert.ok(Math.max(big.w, big.h) <= 512 + 1e-9);
  assert.ok(Math.abs(big.w / big.h - 16 / 9) < 1e-9, 'the cap keeps the aspect ratio');
});

test('space budgets: every node together covers at most its share of the stage; the main cast fits one row', () => {
  const nat = [100, 80, 40];
  const k = areaScale(nat, 1000 * 600);
  assert.ok(Math.abs(nat.reduce((s, r) => s + Math.PI * (r * k) ** 2, 0) - SIZE.areaShare * 600000) < 1e-6);
  assert.equal(areaScale([], 1000), Infinity);
  const row = rowScale([100, 50], 1200);
  assert.ok(Math.abs((2 * 100 + 2 * 50) * row - 0.8 * 1200) < 1e-9);
  assert.equal(rowScale([], 1200), Infinity);
});

test('free space scales all nodes up or down together, within its limits', () => {
  const nodes = [cast(8), cast(2)];
  const tight = drawn(nodes, [1, 1], 256), open = drawn(nodes, [Infinity, Infinity], 256);
  assert.equal(tight.k, SIZE.minScale, 'a crowded view stops at the minimum scale');
  assert.equal(Math.round(open.r[0] * 2), 512, 'with nothing competing the largest node reaches a 512 px circle');
  assert.ok(Math.abs(open.r[0] / open.r[1] - tight.r[0] / tight.r[1]) < 1e-12, 'the proportions never change');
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
