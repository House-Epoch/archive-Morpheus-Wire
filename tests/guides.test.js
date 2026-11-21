import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { guideBytes } from '../src/core/compose/guides.js';
import { HEAD_BOXES, TURNAROUND, frameBox } from '../src/core/compose/dissect.js';

const raw = async name => sharp(await guideBytes(name)).removeAlpha().raw().toBuffer({ resolveWithObject: true });
const black = (r, x, y) => { const i = (y * r.info.width + x) * 3; return r.data[i] < 60 && r.data[i + 1] < 60 && r.data[i + 2] < 60; };
// No pixel on a box's own edge is a line; the pixel just outside each edge is a line (on the sides a line bounds).
// skipX: the x of a divider a box spans on purpose (the whole head strip holds its two head dividers).
function clean(r, b, sides = ['left', 'right', 'top', 'bottom'], skipX = []) {
  for (let x = b.x; x < b.x + b.w; x++) for (const y of [b.y, b.y + b.h - 1]) if (!skipX.some(s => x >= s && x < s + 3)) assert.ok(!black(r, x, y), `line inside ${JSON.stringify(b)} at ${x},${y}`);
  for (let y = b.y; y < b.y + b.h; y++) for (const x of [b.x, b.x + b.w - 1]) assert.ok(!black(r, x, y), `line inside ${JSON.stringify(b)} at ${x},${y}`);
  const mid = { x: b.x + (b.w >> 1), y: b.y + (b.h >> 1) };
  if (sides.includes('left')) assert.ok(black(r, b.x - 1, mid.y), 'line left of ' + JSON.stringify(b));
  if (sides.includes('right')) assert.ok(black(r, b.x + b.w, mid.y), 'line right of ' + JSON.stringify(b));
  if (sides.includes('top')) assert.ok(black(r, mid.x, b.y - 1), 'line above ' + JSON.stringify(b));
  if (sides.includes('bottom')) assert.ok(black(r, mid.x, b.y + b.h), 'line below ' + JSON.stringify(b));
}

test('every cast cut is the clear space between the cast guide\'s own lines', async () => {
  const r = await raw('cast_turnaround');
  for (const [name, b] of [...Object.entries(TURNAROUND.crops), ...Object.entries(HEAD_BOXES)]) clean(r, b, undefined, name === 'strip' ? [1548, 1799] : []);
});

test('every storyboard frame lies inside its cell\'s lines, touching the side lines, 16:9', async () => {
  const r = await raw('storyboard_grid');
  for (let i = 0; i < 4; i++) {
    const b = frameBox(i);
    clean(r, b, ['left', 'right']);
    assert.ok(Math.abs(b.w / b.h - 16 / 9) < 0.01, JSON.stringify(b));
  }
});

test('the cast mannequin template carries the blank cast guide lines exactly and holds a stand-in in every cell, no label text', async () => {
  const blank = await raw('cast_turnaround'), m = await raw('cast_mannequin');
  assert.deepEqual([m.info.width, m.info.height], [2048, 1152]);
  // every black pixel of the blank guide (lines; labels are grey) is black in the template too
  let lines = 0;
  for (let y = 0; y < 1152; y++) for (let x = 0; x < 2048; x++) if (black(blank, x, y)) { lines++; assert.ok(black(m, x, y), `line pixel ${x},${y} is not black in the template`); }
  assert.ok(lines > 10000);
  for (const [name, b] of [...Object.entries(TURNAROUND.crops), ...Object.entries(HEAD_BOXES)]) {
    if (name === 'strip') continue;
    let off = 0, n = 0;
    for (let y = b.y; y < b.y + b.h; y += 4) for (let x = b.x; x < b.x + b.w; x += 4) { n++; const i = (y * 2048 + x) * 3; if (m.data[i] < 250 || m.data[i + 1] < 250 || m.data[i + 2] < 250) off++; }
    assert.ok(off / n > 0.8, name + ' is filled with its stand-in');
  }
});
