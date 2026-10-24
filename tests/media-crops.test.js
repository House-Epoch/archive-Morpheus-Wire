import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { media, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { dissectAfterIngest } from '../src/core/compose/service.js';
import { HEAD_TRIO, TURNAROUND, dissectPropGrid, dissectTurnaround, headThirds } from '../src/core/compose/dissect.js';

const WS = 'workspace_trailer';
const solid = (width, height, color) => sharp({ create: { width, height, channels: 3, background: color } }).png().toBuffer();
const size = async b => { const m = await sharp(b).metadata(); return [m.width, m.height]; };
const pixel = async (bytes, x, y) => { const { data } = await sharp(bytes).extract({ left: x, top: y, width: 1, height: 1 }).raw().toBuffer({ resolveWithObject: true }); return [data[0], data[1], data[2]]; };
// An image painted region by region on white: [{x, y, w, h, color:[r,g,b]}].
async function painted(width, height, regions) {
  const layers = await Promise.all(regions.map(async g => ({ input: await solid(g.w, g.h, { r: g.color[0], g: g.color[1], b: g.color[2] }), left: g.x, top: g.y })));
  return sharp({ create: { width, height, channels: 3, background: '#fff' } }).composite(layers).png().toBuffer();
}

// The head strip painted in three colours, one per third, plus the other four cast crops.
const COLORS = { front: [200, 0, 0], back: [0, 200, 0], icon: [0, 0, 200], eyes: [200, 200, 0] };
const STRIP = [120, 120, 120];
const thirdColors = [[10, 10, 10], [20, 20, 20], [30, 30, 30]];
async function turnaroundSheet() {
  const regions = [...Object.entries(TURNAROUND.crops).filter(([k]) => k !== 'strip').map(([k, c]) => ({ ...c, color: COLORS[k] })),
    { ...TURNAROUND.crops.strip, color: STRIP }, ...headThirds().map(([, r], i) => ({ ...r, color: thirdColors[i] }))];
  return painted(TURNAROUND.width, TURNAROUND.height, regions);
}

async function wired(t) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  const ctx = { repo: s.repo, owner: users[0], storyAtom: { raiseFlag: async () => ({ delivered: true }), linkMedia: async () => ({ delivered: true, held: false }) } };
  let n = 0;
  const put = async (bytes, mime_type = 'image/png', filename = 'image.png') => {
    const m = await media(s.db, 'reserve_media_upload', { project_id: PROJECT, filename, mime_type, size: bytes.length, idempotency_key: 'put-' + (++n) + '-' + Date.now() });
    await s.repo.store(m.object_path, bytes, mime_type);
    await media(s.db, 'finalize_media_upload', { project_id: PROJECT, media_id: m.media_id, idempotency_key: 'fin-' + n + '-' + Date.now() });
    return m.media_id;
  };
  const bytes = async id => s.repo.download((await s.repo.media(users[0], 'media_capability', { project_id: PROJECT, media_id: id })).object_path);
  return { s, ctx, put, bytes };
}

const turnaroundJob = (node, role, extra = {}) => ({ job_id: 'job_' + 'd'.repeat(32), project_id: PROJECT, workspace_id: WS,
  spec: { route: 'cast_turnaround', association: { node, role, slot: 'cast_turnaround', workspace_id: WS }, dissect: { kind: 'turnaround', ...extra } } });

test('head strip: the strip is still one crop; its three equal thirds tile it exactly, named profile left, profile right, back of head', () => {
  assert.deepEqual(HEAD_TRIO, ['profile_left', 'profile_right', 'back_head']);
  assert.deepEqual(TURNAROUND.crops.strip, { x: 1296, y: 949, w: 752, h: 197 });
  const thirds = headThirds();
  assert.deepEqual(thirds.map(([, r]) => r.w), [251, 250, 251]);
  assert.deepEqual(thirds.map(([, r]) => r.h), [197, 197, 197]);
  assert.equal(thirds[0][1].x, TURNAROUND.crops.strip.x);
  for (let i = 1; i < 3; i++) assert.equal(thirds[i][1].x, thirds[i - 1][1].x + thirds[i - 1][1].w, 'thirds are contiguous');
  assert.equal(thirds[2][1].x + thirds[2][1].w, TURNAROUND.crops.strip.x + TURNAROUND.crops.strip.w, 'no pixel of the strip is left out');
});

test('turnaround cut: front, back, icon, eyes, strip and the three head thirds at their lines', async () => {
  const parts = await dissectTurnaround(await turnaroundSheet());
  assert.deepEqual(Object.keys(parts).sort(), ['back', 'back_head', 'eyes', 'front', 'icon', 'profile_left', 'profile_right', 'sheet', 'strip'].sort());
  assert.deepEqual(await size(parts.strip), [752, 197]);
  // The thirds are painted over the strip, so its left and right ends carry the first and last third's colour.
  assert.deepEqual(await pixel(parts.strip, 1, 98), thirdColors[0], 'strip starts at the left profile');
  assert.deepEqual(await pixel(parts.strip, 750, 98), thirdColors[2], 'strip ends at the back of head');
  assert.deepEqual(await size(parts.profile_left), [251, 197]);
  assert.deepEqual(await size(parts.profile_right), [250, 197]);
  assert.deepEqual(await size(parts.back_head), [251, 197]);
  for (const [i, k] of HEAD_TRIO.entries()) {
    const [w, h] = await size(parts[k]);
    assert.deepEqual(await pixel(parts[k], 1, 1), thirdColors[i], k + ' top-left');
    assert.deepEqual(await pixel(parts[k], w - 2, h - 2), thirdColors[i], k + ' bottom-right');
  }
  assert.deepEqual(await pixel(parts.icon, 376, 376), COLORS.icon, 'icon untouched by the head cut');
});

test('mark: the strip stays and one mark crop over it replaces the three thirds', async () => {
  const parts = await dissectTurnaround(await turnaroundSheet(), { mark: true });
  assert.deepEqual(await size(parts.strip), [752, 197]);
  assert.deepEqual(await size(parts.mark), [752, 197]);
  for (const k of HEAD_TRIO) assert.equal(parts[k], undefined, k + ' is not cut for a mark');
});

test('base sheet: icon stays the node icon, head thirds and strip link as references', async t => {
  const { s, ctx, put, bytes } = await wired(t);
  const sheet = await put(await turnaroundSheet());
  const out = await dissectAfterIngest(ctx, turnaroundJob('character_base_test', 'reference'), { media_id: sheet, bytes: await bytes(sheet), mime: 'image/png' });
  assert.deepEqual(out.media.map(m => m.crop), ['front', 'back', 'icon', 'eyes', 'strip', 'profile_left', 'profile_right', 'back_head']);
  const links = (await media(s.db, 'node_links', { project_id: PROJECT, node: 'character_base_test', tagged: true })).links;
  assert.deepEqual(links.filter(l => l.variant === 'clean').map(l => [l.role, l.slot]).sort(), [
    ['icon', 'cast_turnaround_icon'], ['reference', 'cast_turnaround_back'], ['reference', 'cast_turnaround_back_head'], ['reference', 'cast_turnaround_eyes'],
    ['reference', 'cast_turnaround_front'], ['reference', 'cast_turnaround_profile_left'], ['reference', 'cast_turnaround_profile_right'], ['reference', 'cast_turnaround_strip']]);
});

test('state sheet: its icon is never the node icon; it links as state_icon, every other crop as role state', async t => {
  const { s, ctx, put, bytes } = await wired(t);
  const sheet = await put(await turnaroundSheet());
  await dissectAfterIngest(ctx, turnaroundJob('state_julie_wet', 'state'), { media_id: sheet, bytes: await bytes(sheet), mime: 'image/png' });
  const links = (await media(s.db, 'node_links', { project_id: PROJECT, node: 'state_julie_wet', tagged: true })).links.filter(l => l.variant === 'clean');
  assert.ok(!links.some(l => l.role === 'icon'), 'a state never holds the icon role');
  assert.deepEqual(links.filter(l => l.slot === 'state_icon').map(l => l.role), ['state']);
  assert.equal(links.filter(l => l.role === 'state').length, 8, 'every crop of a state sheet is a state link');
});

test('mark sheet: strip and cast_turnaround_mark linked, no head thirds', async t => {
  const { s, ctx, put, bytes } = await wired(t);
  const sheet = await put(await turnaroundSheet());
  const out = await dissectAfterIngest(ctx, turnaroundJob('character_marked_test', 'reference', { mark: true }), { media_id: sheet, bytes: await bytes(sheet), mime: 'image/png' });
  assert.deepEqual(out.media.map(m => m.crop), ['front', 'back', 'icon', 'eyes', 'strip', 'mark']);
  const links = (await media(s.db, 'node_links', { project_id: PROJECT, node: 'character_marked_test', tagged: true })).links.filter(l => l.variant === 'clean');
  assert.ok(links.some(l => l.slot === 'cast_turnaround_mark' && l.role === 'reference'));
  assert.ok(links.some(l => l.slot === 'cast_turnaround_strip'));
  assert.ok(!links.some(l => String(l.slot).includes('profile') || String(l.slot).includes('back_head')));
});

test('prop grid of five states: 3×2 square cells from a 3:2 canvas; the padding slot is never cut or linked; cell 0 is the only icon', async t => {
  // 5 cells → 3 cols × 2 rows; slot 5 (row 1, col 2) is white padding.
  const reds = [[250, 0, 0], [0, 250, 0], [0, 0, 250], [250, 250, 0], [0, 250, 250]];
  const grid = await painted(1536, 1024, reds.map((color, i) => ({ x: (i % 3) * 512, y: Math.floor(i / 3) * 512, w: 512, h: 512, color })));
  const cells = await dissectPropGrid(grid, 5);
  assert.equal(cells.length, 5, 'only the first N cells are cut');
  for (const [i, c] of cells.entries()) { assert.deepEqual(await size(c), [512, 512]); assert.deepEqual(await pixel(c, 256, 256), reds[i]); }

  const { s, ctx, put, bytes } = await wired(t);
  const gridId = await put(grid);
  const nodes = ['prop_five_base', 'state_five_1', 'state_five_2', 'state_five_3', 'state_five_4'];
  const job = { job_id: 'job_' + 'e'.repeat(32), project_id: PROJECT, workspace_id: WS, spec: { route: 'prop_grid', association: { node: nodes[0], role: 'reference', slot: 'prop_grid', workspace_id: WS },
    dissect: { kind: 'prop_grid', cells: nodes.map(node => ({ node })) } } };
  const out = await dissectAfterIngest(ctx, job, { media_id: gridId, bytes: await bytes(gridId), mime: 'image/png' });
  assert.deepEqual(out.media.map(c => c.cell_index), [0, 1, 2, 3, 4]);
  for (const [i, node] of nodes.entries()) {
    const links = (await media(s.db, 'node_links', { project_id: PROJECT, node, tagged: true })).links.filter(l => l.variant === 'clean');
    assert.deepEqual(links.map(l => [l.role, l.slot, l.association_meta.cell_index]), [[i === 0 ? 'icon' : 'state', 'prop_grid_cell', i]], node);
  }
});

test('prop grid: the canvas must be the shape ratio (±4 %); a 1:1 canvas for five states is refused', async () => {
  const square = await solid(1024, 1024, '#fff');
  await assert.rejects(dissectPropGrid(square, 5), /unexpected_aspect_ratio/);
  assert.equal((await dissectPropGrid(await solid(1024, 1024, '#fff'), 3)).length, 3, '3 states: 2×2 on a 1:1 canvas is the shape ratio');
});

test('prop grid of two states on a 16:9 canvas: square cells of the column pitch, white padding under them, never cut', async () => {
  // 2 states → 2 cols × 1 row → nearest supported ratio 16:9. Cells are 800×800 (the smaller pitch), the band below is padding.
  const grid = await painted(1600, 900, [{ x: 0, y: 0, w: 800, h: 800, color: [250, 0, 0] }, { x: 800, y: 0, w: 800, h: 800, color: [0, 0, 250] }]);
  const cells = await dissectPropGrid(grid, 2);
  assert.equal(cells.length, 2);
  assert.deepEqual(await size(cells[0]), [800, 800]);
  assert.deepEqual(await pixel(cells[0], 400, 400), [250, 0, 0]);
  assert.deepEqual(await pixel(cells[1], 400, 400), [0, 0, 250]);
  assert.deepEqual(await pixel(grid, 400, 880), [255, 255, 255], 'the band under the grid is white padding');
});
