import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { fitText, TEXT_FLOOR } from '../src/core/compose/text.js';
import { cellParagraphs, layoutCells, panelLayoutSheet, shotLayoutSheet, singleCellSheet, SHOT_LAYOUT } from '../src/core/compose/layout-sheet.js';
import { TURNAROUND, STORYBOARD, dissectPropGrid, dissectStoryboard, dissectTurnaround, frameBox, propGridShape } from '../src/core/compose/dissect.js';
import { CAST_CAP, castItems, castSheet, differenceKey, locationItems, locationSheet, priorityPack, propItems, propSheet, resolveAt, reuseFor } from '../src/core/compose/reference-sheets.js';
import { BOARD, bandParagraphs, bandRect, castSidebarLayout, composeDirectorBoard, frameRect } from '../src/core/compose/director-board.js';

const solid = (width, height, color) => sharp({ create: { width, height, channels: 3, background: color } }).png().toBuffer();
const size = async b => { const m = await sharp(b).metadata(); return [m.width, m.height]; };
const pixel = async (bytes, x, y) => { const { data } = await sharp(bytes).extract({ left: x, top: y, width: 1, height: 1 }).raw().toBuffer({ resolveWithObject: true }); return [data[0], data[1], data[2]]; };
// An image painted region by region: [{x, y, w, h, color:[r,g,b]}] on black.
async function painted(width, height, regions) {
  const layers = await Promise.all(regions.map(async g => ({ input: await solid(g.w, g.h, { r: g.color[0], g: g.color[1], b: g.color[2] }), left: g.x, top: g.y })));
  return sharp({ create: { width, height, channels: 3, background: '#000' } }).composite(layers).png().toBuffer();
}
const TP = n => ({ time_point: 'time_point_000' + n, location: 'Diner', time_of_day: 'night', cast: ['Julie', 'Evan Mercer'], props: ['locket'], action: 'Julie slides the locket across the counter.',
  verbatim: 'VERBATIM SOURCE TEXT ' + n, dialogue: [{ speaker: 'Julie', line: 'Keep it.' }] });

test('text auto-fit: less text prints bigger, more text smaller, never below the 6 px floor', () => {
  const box = { width: 900, height: 560 };
  const short = fitText(['1 · time_point_0001', 'CAST: Julie'], box), long = fitText(Array(12).fill('ACTION: ' + 'a long description of what happens on screen '.repeat(4)), box);
  assert.ok(short.font_size > long.font_size);
  assert.ok(long.font_size >= TEXT_FLOOR);
  const flood = fitText([('word ').repeat(20000)], box);
  assert.equal(flood.font_size, TEXT_FLOOR);
  assert.equal(flood.overflow, true);
  assert.match(flood.lines.at(-1), /…$/);
});

test('shot layout sheet: 2×2 at 2016×1134, each cell only its own graph details, never source text', async () => {
  const tps = [1, 2, 3, 4].map(TP);
  const sheet = await shotLayoutSheet(tps);
  assert.deepEqual(await size(sheet.bytes), [2016, 1134]);
  assert.deepEqual(sheet.cells.map(c => [c.x, c.y, c.width, c.height]), [[0, 0, 1008, 567], [1008, 0, 1008, 567], [0, 567, 1008, 567], [1008, 567, 1008, 567]]);
  for (const c of sheet.cells) {
    const text = c.lines.join(' ');
    assert.match(text, /LOCATION: Diner/); assert.match(text, /CAST: Julie, Evan Mercer/);
    assert.doesNotMatch(text, /VERBATIM|Keep it/, 'source text rides in the prompt, not the cell');
    assert.ok(c.font_size >= 6);
  }
  assert.equal(sheet.cells[0].time_point, 'time_point_0001');
  // Fewer time points (a location change split the board): the remaining cells stay empty.
  const three = layoutCells(tps.slice(0, 3), SHOT_LAYOUT);
  assert.deepEqual(three.map(c => Boolean(c.lines)), [true, true, true, false]);
  // A sparse cell prints larger than a crowded one.
  const sparse = layoutCells([{ time_point: 'time_point_0001' }, { ...TP(2), action: 'x '.repeat(400) }], SHOT_LAYOUT);
  assert.ok(sparse[0].font_size > sparse[1].font_size);
  assert.deepEqual(cellParagraphs({ time_point: 'time_point_0009' }, 3), ['3 · time_point_0009']);
  assert.deepEqual(await size((await singleCellSheet(TP(1))).bytes), [1008, 567]);
  const page = await panelLayoutSheet(tps.slice(0, 4));
  assert.deepEqual(await size(page.bytes), [1024, 1536]);
  assert.equal(page.cells.length, 4);
  await assert.rejects(shotLayoutSheet([]), /invalid_layout/);
});

test('dissect a cast turnaround at the template lines: A 644×1146, B 645×1146, C 747×749, D 747×196, E strip 747×195', async () => {
  const colors = { front: [200, 0, 0], back: [0, 200, 0], icon: [0, 0, 200], eyes: [200, 200, 0], strip: [0, 200, 200] };
  const sheet = await painted(2048, 1152, Object.entries(TURNAROUND.crops).map(([k, c]) => ({ ...c, color: colors[k] })));
  const parts = await dissectTurnaround(sheet);
  assert.deepEqual(await size(parts.front), [644, 1146]); assert.deepEqual(await size(parts.back), [645, 1146]);
  assert.deepEqual(await size(parts.icon), [747, 749]); assert.deepEqual(await size(parts.eyes), [747, 196]); assert.deepEqual(await size(parts.strip), [747, 195]);
  for (const k of Object.keys(colors)) {
    const [w, h] = await size(parts[k]);
    assert.deepEqual(await pixel(parts[k], 1, 1), colors[k], k + ' top-left');
    assert.deepEqual(await pixel(parts[k], w - 2, h - 2), colors[k], k + ' bottom-right');
  }
  // The same ratio at another size is brought to 2048×1152 first; another ratio is refused.
  const big = await sharp(sheet).resize(4096, 2304, { kernel: 'nearest' }).png().toBuffer();
  assert.deepEqual(await pixel((await dissectTurnaround(big)).icon, 370, 370), colors.icon);
  await assert.rejects(dissectTurnaround(await solid(1000, 1000, '#fff')), /unexpected_aspect_ratio/);
});

test('prop grid: cols = ceil(√N), rows = ceil(N÷cols), nearest supported ratio; cell i cut in order', async () => {
  assert.deepEqual(propGridShape(1), { cells: 1, cols: 1, rows: 1, aspect_ratio: '1:1' });
  assert.deepEqual(propGridShape(3), { cells: 3, cols: 2, rows: 2, aspect_ratio: '1:1' });
  assert.deepEqual(propGridShape(5), { cells: 5, cols: 3, rows: 2, aspect_ratio: '3:2' });
  assert.deepEqual(propGridShape(7), { cells: 7, cols: 3, rows: 3, aspect_ratio: '1:1' });
  assert.throws(() => propGridShape(0), /invalid_prop_grid/);
  const reds = [[250, 0, 0], [0, 250, 0], [0, 0, 250], [250, 250, 0], [0, 250, 250]];
  const grid = await painted(1536, 1024, reds.map((color, i) => ({ x: (i % 3) * 512, y: Math.floor(i / 3) * 512, w: 512, h: 512, color })));
  const cells = await dissectPropGrid(grid, 5);
  assert.equal(cells.length, 5);
  for (const [i, c] of cells.entries()) { assert.deepEqual(await size(c), [512, 512]); assert.deepEqual(await pixel(c, 256, 256), reds[i]); }
});

test('storyboard: 2016×1134 → four 1008×567 cells → cut inside the 3 px guide lines → 1008×567 original → 1088×612 for the board', async () => {
  const regions = [];
  for (let i = 0; i < 4; i++) {
    const x = (i % 2) * 1008, y = Math.floor(i / 2) * 567, c = [10 * (i + 1), 100, 200];
    // The guide's lines are black (3 px, inside the cell); the clear inside is the frame.
    regions.push({ x, y, w: 1008, h: 567, color: [0, 0, 0] }, { x: x + 3, y: y + 3, w: 1002, h: 561, color: c });
  }
  const grid = await painted(2016, 1134, regions);
  const frames = await dissectStoryboard(grid, 4);
  assert.equal(frames.length, 4);
  for (const [i, f] of frames.entries()) {
    assert.deepEqual(await size(f.original), [1008, 567]);
    assert.deepEqual(await size(f.board), [1088, 612]);
    assert.deepEqual(await pixel(f.original, 0, 0), [10 * (i + 1), 100, 200], 'no guide line left at the top');
    assert.deepEqual(await pixel(f.original, 1007, 566), [10 * (i + 1), 100, 200], 'no guide line left at the bottom');
  }
  assert.deepEqual(frameBox(3), { x: 1011, y: 570, w: 1002, h: 561 }, "inside the cell's 3 px lines: the whole clear cell is the frame");
  assert.equal((await dissectStoryboard(grid, 2)).length, 2);
  await assert.rejects(dissectStoryboard(grid, 5), /invalid_request/);
});

test('storyboard checks: every cut frame is checked; a blank frame is marked and the other frames continue', async () => {
  const noise = (width, height) => sharp({ create: { width, height, channels: 3, noise: { type: 'gaussian', mean: 128, sigma: 50 } } }).png().toBuffer();
  const grid = await sharp(await noise(2016, 1134)).composite([{ input: await solid(1008, 567, { r: 9, g: 9, b: 9 }), left: 1008, top: 0 }]).png().toBuffer();
  const frames = await dissectStoryboard(grid, 4);
  assert.equal(frames.length, 4, 'a blank frame does not stop the cut');
  assert.deepEqual(frames[1].problems, ['blank']);
  assert.equal(frames[1].ok, false);
  for (const i of [0, 2, 3]) assert.deepEqual([frames[i].problems, frames[i].ok], [[], true], 'frame ' + i);
  assert.deepEqual(await size(frames[1].original), [1008, 567], 'the marked frame is still kept as cut');
});

test('time point resolve: the state whose time points include T, else the identity', () => {
  const julie = { node: 'character_julie', images: { front: 'base' }, states: [{ node: 'state_julie_wet', time_points: ['time_point_0003'], images: { front: 'wet' } }] };
  assert.equal(resolveAt(julie, 'time_point_0001').images.front, 'base');
  assert.deepEqual([resolveAt(julie, ['time_point_0002', 'time_point_0003']).node, resolveAt(julie, ['time_point_0003']).state], ['state_julie_wet', true]);
  // A state's look applies only at its pinned time points: not before, not after, and never by a partial ID match.
  assert.equal(resolveAt(julie, 'time_point_0004').state, false);
  assert.equal(resolveAt({ ...julie, states: [{ node: 's', time_points: 'time_point_00031', images: { front: 'x' } }] }, 'time_point_0003').state, false);
});

test('states: identical differences on one identity share one look (the first with media); other differences never share', () => {
  const states = [
    { node: 'state_a', time_points: ['time_point_0002'], differences: 'wet hair,  torn coat', images: {} },
    { node: 'state_b', time_points: ['time_point_0004'], differences: 'wet hair, torn coat', images: { front: 'wet' } },
    { node: 'state_c', time_points: ['time_point_0005'], differences: 'bruised', images: { front: 'bruise' } },
    { node: 'state_d', time_points: ['time_point_0006'], differences: { coat: 'torn', hair: 'wet' }, images: {} },
    { node: 'state_e', time_points: ['time_point_0007'], differences: { hair: 'wet', coat: 'torn' }, images: {} },
    { node: 'state_f', time_points: ['time_point_0008'], images: {} },
  ];
  const julie = { node: 'character_julie', images: { front: 'base' }, states };
  const at2 = resolveAt(julie, 'time_point_0002');
  assert.deepEqual([at2.node, at2.images.front, at2.reused], ['state_b', 'wet', true], 'state_a reuses the media of state_b');
  assert.deepEqual([resolveAt(julie, 'time_point_0004').node, resolveAt(julie, 'time_point_0004').reused], ['state_b', false]);
  assert.equal(resolveAt(julie, 'time_point_0005').images.front, 'bruise', 'other differences keep their own look');
  assert.deepEqual(resolveAt(julie, 'time_point_0006').node, 'state_d', 'no media in the group: nothing to reuse yet');
  const at8 = resolveAt(julie, 'time_point_0008');
  assert.deepEqual([at8.node, at8.reused], ['state_f', false], 'a state with no differences is never reused');
  assert.equal(at8.images.front, undefined);

  assert.deepEqual(reuseFor(states).map(r => [r.node, r.source, r.reuses]), [
    ['state_a', 'state_b', true], ['state_b', 'state_b', false], ['state_c', 'state_c', false],
    ['state_d', null, false], ['state_e', null, false], ['state_f', null, false]]);
  assert.equal(differenceKey({}), null);
});

test('priority-drop: top images keep a usable size; crowding cuts the lowest priority first, never a higher one', () => {
  const few = priorityPack([{ width: 648, height: 1152, priority: 0 }, { width: 648, height: 1152, priority: 1 }]);
  assert.equal(few.rows, 1); assert.deepEqual(few.cut, []);
  assert.ok(few.row_height > 1000);
  const many = Array.from({ length: 80 }, (_, i) => ({ width: 1000, height: 1000, priority: i }));
  const packed = priorityPack(many);
  assert.ok(packed.row_height >= 288, 'never below usable resolution');
  assert.ok(packed.cut.length > 0);
  assert.deepEqual(packed.cut, many.slice(many.length - packed.cut.length).map((_, k) => many.length - packed.cut.length + k), 'only the lowest priorities are cut');
  // Display order is not priority order: a low-priority image placed early is still the first one cut.
  const mixed = priorityPack([{ width: 4000, height: 1000, priority: 99 }, ...Array.from({ length: 30 }, (_, i) => ({ width: 1000, height: 1000, priority: i }))]);
  assert.equal(mixed.cut[0], 0);
});

test('cast sheet: only up to 9 cast by billing; every front before any back; crowding cuts the rest, lowest billing first', async () => {
  const img = await solid(64, 114, '#888'), wide = await solid(752, 197, '#444'), sq = await solid(752, 752, '#666');
  const cast = Array.from({ length: 11 }, (_, i) => ({ node: 'character_c' + (i + 1), billing: i + 1, images: { front: img, back: img, icon: sq, eyes: wide, rest: [wide] } }));
  const { items, dropped } = castItems(cast);
  assert.deepEqual(dropped, ['character_c10', 'character_c11']);
  assert.equal(new Set(items.map(i => i.node)).size, CAST_CAP);
  const fronts = items.filter(i => i.key.endsWith(':front')), backs = items.filter(i => i.key.endsWith(':back'));
  assert.ok(Math.max(...fronts.map(i => i.priority)) < Math.min(...backs.map(i => i.priority)));
  const sheet = await castSheet(cast);
  assert.deepEqual(await size(sheet.bytes), [2048, 1152]);
  assert.ok(sheet.cut.length > 0);
  assert.ok(sheet.cut.every(k => /:(rest_1|eyes|icon)$/.test(k)), 'fronts and backs survive: ' + sheet.cut.join(','));
  assert.ok(sheet.placed.some(p => p.key === 'character_c9:front'));
  assert.deepEqual(sheet.dropped_cast, ['character_c10', 'character_c11']);
});

test('cast sheet never takes a blank entry: a cast member with no front is refused as references_missing, no sheet made', async () => {
  const front = await solid(648, 1152, '#0a0');
  await assert.rejects(castSheet([{ node: 'character_julie', images: { front } }, { node: 'character_ghost', images: {} }]),
    err => err.message === 'references_missing' && JSON.stringify(err.details.entities) === JSON.stringify([{ node: 'character_ghost', kind: 'cast', missing: ['front'] }]));
});

test('location sheet: icon first, sub-locations by connection count, top-down last (lowest priority); prop sheet by connection count', async () => {
  const a = await solid(2048, 1152, '#aaa'), b = await solid(512, 512, '#bbb');
  const loc = { node: 'location_diner', topdown: a, icon: b, sublocations: [{ node: 'sublocation_booth', icon: b, connections: 2 }, { node: 'sublocation_counter', icon: b, connections: 7 }] };
  assert.deepEqual(locationItems(loc).map(i => i.key), ['location_diner:icon', 'sublocation_counter:icon', 'sublocation_booth:icon', 'location_diner:topdown']);
  const sheet = await locationSheet(loc);
  assert.deepEqual(await size(sheet.bytes), [2048, 1152]);
  assert.equal(sheet.placed[0].key, 'location_diner:icon');
  assert.deepEqual(propItems([{ node: 'prop_cup', cell: b, connections: 1 }, { node: 'prop_locket', cell: b, connections: 5 }]).map(i => i.key), ['prop_locket', 'prop_cup']);
  assert.deepEqual(await size((await propSheet([{ node: 'prop_locket', cell: b, connections: 1 }])).bytes), [2048, 1152]);
});

test('director board sidebar tiers: exact pixel spec, inside the 1479×1274 cast area, no overlaps', () => {
  const inArea = parts => parts.every(p => p.x >= 0 && p.y >= 0 && p.x + p.width <= 1479 && p.y + p.height <= 1274);
  const overlap = parts => parts.some((a, i) => parts.some((b, j) => j > i && a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height));
  const one = castSidebarLayout(1);
  assert.deepEqual(one.map(p => [p.piece, p.width, p.height]), [['front', 391, 696], ['back', 391, 696], ['icon', 695, 695], ['eyes', 1479, 386], ['strip_1', 490, 190], ['strip_2', 490, 190], ['strip_3', 490, 190]]);
  assert.deepEqual(castSidebarLayout(2).map(p => [p.piece, p.x, p.y, p.width, p.height]), [['sheet', 173, 0, 1132, 637], ['sheet', 173, 637, 1132, 637]]);
  for (const [n, W] of [[3, 491], [4, 367], [5, 293]]) {
    const parts = castSidebarLayout(n), fw = Math.floor((W - 3) / 2);
    assert.equal(parts.length, 7 * n); assert.equal(new Set(parts.map(p => p.cast)).size, n);
    const card = parts.filter(p => p.cast === 0), by = Object.fromEntries(card.map(p => [p.piece, p]));
    assert.deepEqual([by.front.width, by.front.height, by.back.width], [fw, Math.round(fw * 16 / 9), fw]);
    assert.deepEqual([by.icon.width, by.icon.height, by.eyes.width, by.eyes.height], [W, W, W, Math.round(W * 386 / 1479)]);
    const sw = Math.floor((W - 6) / 3);
    assert.deepEqual([by.strip_1.width, by.strip_1.height, by.strip_3.width], [sw, Math.round(sw * 0.75), sw]);
    assert.equal(new Set(parts.map(p => p.y)).size, new Set(card.map(p => p.y)).size, 'same y for all columns');
    assert.ok(inArea(parts), 'card fits ' + n);
    assert.ok(parts.filter(p => p.piece === 'icon').every((p, i) => p.x === parts.find(q => q.piece === 'icon').x + i * (W + 3)), '3 px column gaps');
  }
  const GRID = [[0, 11], [741, 11], [0, 429], [741, 429], [0, 847], [741, 847]];
  const six = castSidebarLayout(6);
  assert.ok(six.every(p => p.piece === 'sheet' && p.width === 738 && p.height === 415));
  assert.deepEqual(six.map(p => [p.x, p.y]), GRID);
  const nine = castSidebarLayout(9);
  assert.equal(nine.length, 18); assert.ok(nine.every(p => p.width === 234 && p.height === 416));
  assert.deepEqual(nine.slice(0, 2).map(p => [p.cast, p.piece]), [[0, 'front'], [0, 'back']]);
  assert.equal(nine[1].x - nine[0].x, 237, '3 px gaps');
  assert.deepEqual(castSidebarLayout(12).map(p => p.piece), Array(12).fill('front'));
  assert.equal(castSidebarLayout(25).length, 18);
  assert.equal(castSidebarLayout(19).length, 18);
  for (const n of [1, 2, 3, 4, 5, 6, 7, 9, 10, 18, 19]) { const p = castSidebarLayout(n); assert.ok(inArea(p), 'tier ' + n); assert.ok(!overlap(p), 'overlap tier ' + n); }
  // Frames and bands, and the sidebar, on the 5040×2160 canvas.
  assert.deepEqual([0, 1, 2, 3].map(i => [frameRect(i).x, frameRect(i).y]), [[188, 32], [1788, 32], [188, 1096], [1788, 1096]]);
  assert.deepEqual(frameRect(3), { x: 1788, y: 1096, width: 1568, height: 882 });
  assert.deepEqual(bandRect(3), { x: 1788, y: 1978, width: 1568, height: 150 });
  assert.equal(32 + 882 + 150 + 32, 1096); assert.equal(bandRect(3).y + bandRect(3).height, 2128, '32 px bottom margin');
  assert.equal(2160 - 2128, 32); assert.equal(188, (3544 - (2 * 1568 + 32)) / 2); assert.equal(1788 - (188 + 1568), 32);
  assert.ok(frameRect(1).x + 1568 < BOARD.sidebar.x);
  assert.equal(BOARD.band_text_max, 28);
  assert.equal(BOARD.sidebar.x + BOARD.sidebar.w, 5023);
  assert.ok(BOARD.location.y + BOARD.location.h <= 2160 && BOARD.cast.y + BOARD.cast.h < BOARD.location.y);
  assert.deepEqual(bandParagraphs(TP(1)), ['Julie slides the locket across the counter.', 'JULIE: "Keep it."', 'VERBATIM SOURCE TEXT 1']);
});

test('director board composed at 5040×2160: frames in place, cast sidebar, location top-down', async () => {
  const frames = await Promise.all([1, 2, 3, 4].map(async n => ({ ...TP(n), image: await solid(1008, 567, { r: 20 * n, g: 0, b: 90 }) })));
  const julie = { node: 'character_julie', images: { front: await solid(648, 1152, '#0f0'), back: await solid(648, 1152, '#0a0'), icon: await solid(752, 752, '#00f'), eyes: await solid(752, 197, '#ff0'), strip: await solid(752, 197, '#0ff') } };
  const board = await composeDirectorBoard({ frames, cast: [julie], location: await solid(2048, 1152, '#f0f') });
  assert.deepEqual(await size(board.bytes), [5040, 2160]); assert.equal(board.frames, 4);
  for (const i of [0, 3]) { const r = frameRect(i); assert.deepEqual(await pixel(board.bytes, r.x + 600, r.y + 300), [20 * (i + 1), 0, 90]); }
  assert.deepEqual(await pixel(board.bytes, BOARD.cast.x + 100, BOARD.cast.y + 300), [0, 255, 0], 'A front');
  assert.deepEqual(await pixel(board.bytes, BOARD.cast.x + 1000, BOARD.cast.y + 300), [0, 0, 255], 'C icon');
  assert.deepEqual(await pixel(board.bytes, BOARD.location.x + 700, BOARD.location.y + 400), [255, 0, 255], 'location top-down');
  await assert.rejects(composeDirectorBoard({ frames: [] }), /invalid_board/);
  await assert.rejects(composeDirectorBoard({ frames: [1, 2, 3, 4, 5, 6, 7].map(TP) }), /invalid_board/, 'at most 6 frames');
});

test('the cell guide holds each cell number and its verbatim source text', async () => {
  const { cellParagraphs } = await import('../src/core/compose/layout-sheet.js');
  const p = cellParagraphs({ time_point: 'time_point_0003', source: '  A cup slides along the bar. ', action: 'The cup slides.' }, 3);
  assert.deepEqual(p, ['3 · time_point_0003', 'ACTION: The cup slides.', 'SOURCE: A cup slides along the bar.'], 'source last, so crowding never cuts the action');
});

test('location sheet maximizes top-down width to fill remaining space when placed last on its row, and castItems interleaves by piece rank', async () => {
  const topdown = await solid(2048, 1152, '#f0f');
  const icon = await solid(752, 752, '#0ff');
  const loc = { node: 'location_grand_hall', topdown, icon, sublocations: [] };
  const sheet = await locationSheet(loc);
  const placedIcon = sheet.placed.find(p => p.key === 'location_grand_hall:icon');
  const placedTop = sheet.placed.find(p => p.key === 'location_grand_hall:topdown');
  assert.ok(placedIcon && placedTop);
  assert.ok(placedTop.width > 1200, 'top-down expands to fill remaining horizontal width');
  assert.ok(placedTop.height > 700, 'top-down expands to fill available height');

  const front = await solid(644, 1146, '#0f0');
  const back = await solid(645, 1146, '#0a0');
  const eyes = await solid(747, 196, '#ff0');
  const { items } = castItems([
    { node: 'character_mei', billing: 1, images: { front, back, icon, eyes } },
    { node: 'character_min_ju', billing: 2, images: { front, back, icon, eyes } },
  ]);
  assert.deepEqual(
    items.map(i => i.key),
    [
      'character_mei:front', 'character_min_ju:front',
      'character_mei:back', 'character_min_ju:back',
      'character_mei:icon', 'character_min_ju:icon',
      'character_mei:eyes', 'character_min_ju:eyes',
    ],
    'cast items interleave by piece rank so all cast fronts/backs stay together on the top row'
  );
});

test('the text band drops source that only repeats the action', () => {
  assert.deepEqual(bandParagraphs({ action: 'Ada claims the corners, presses her positions and talks.', verbatim: 'He claims the corners, presses her positions and talks.', dialogue: [] }), ['Ada claims the corners, presses her positions and talks.']);
  assert.deepEqual(bandParagraphs({ action: 'Ada waits.', verbatim: 'The rain has not stopped since morning.', dialogue: [] }), ['Ada waits.', 'The rain has not stopped since morning.']);
});

test('the text band does not repeat a spoken line in the source under it', () => {
  const band = bandParagraphs({ action: 'Ada warns Bo.', verbatim: '"Stand back," Ada said. The rain did not stop.', dialogue: [{ speaker: 'Ada', line: 'Stand back,' }] });
  assert.equal(band.filter(p => p.includes('Stand back')).length, 1);
  assert.ok(band.some(p => p.includes('The rain did not stop')));
});
