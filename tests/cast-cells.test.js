import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { media, users, PROJECT } from './helpers.js';
import { stack } from './stack.js';
import { CAST_CELL_PIECES, composeCastSheet, makeCastCells } from '../src/core/compose/cast-cells.js';
import { CAST_CELLS } from '../src/core/compose/guides.js';
import { castCellPrompt } from '../src/core/prompts/presets.js';
import { priceSlot } from '../src/core/execution/waves.js';
import { sizeFor } from '../src/core/execution/openai-images.js';

const WS = 'workspace_main', NODE = 'character_ada';
const COLOR = { front: [200, 30, 30], portrait: [30, 200, 30], back: [30, 30, 200], eyes: [200, 200, 30], profile_left: [200, 30, 200], profile_right: [30, 200, 200], back_head: [120, 60, 20] };
const pieceOf = prompt => Object.keys(COLOR).find(p => prompt.includes({ front: 'FRONT view', portrait: 'face portrait', back: 'BACK view', eyes: 'both eyes', profile_left: 'LEFT profile', profile_right: 'RIGHT profile', back_head: 'back of the head' }[p]));
const mean = async b => { const { channels } = await sharp(b).stats(); return channels.slice(0, 3).map(c => Math.round(c.mean)); };

test('a cast sheet is seven priced pictures: 0.1 credit each, 0.7 for the sheet, sized to the cell shapes', () => {
  const item = priceSlot(WS, { node: NODE, slot: 'cast_cells', kind: 'reference' });
  assert.deepEqual([item.key, item.route, item.credits], [NODE + ':cast_cells', 'cast_cells', 0.7]);
  assert.deepEqual(['front', 'portrait', 'eyes', 'profile_left'].map(p => sizeFor({ front: 644 / 1146, portrait: 747 / 749, eyes: 747 / 196, profile_left: 250 / 195 }[p])),
    ['1024x1536', '1024x1024', '1536x1024', '1536x1024']);
  const f = { style_line: 'Warm film.', name: 'Ada', appearance: 'Tall.', age: '40', wardrobe: 'grey coat' };
  assert.match(castCellPrompt('front', { ...f, photo: true }), /Match the person in image 2 exactly/);
  assert.match(castCellPrompt('back', f), /same person as images 2 and 3/i);
  assert.doesNotMatch(castCellPrompt('portrait', f), /image 2/, 'no photo, no image 2');
});

test('cast cells: step 1 front and portrait, step 2 from them; placed in the guide and cut so every piece is exactly its picture; the portrait is the thumbnail', async t => {
  const s = await stack(); t.after(s.close);
  const put = async (bytes, n) => {
    const m = await media(s.db, 'reserve_media_upload', { project_id: PROJECT, filename: 'style.png', mime_type: 'image/png', size: bytes.length, idempotency_key: 'put-style-000' + n });
    await s.repo.store(m.object_path, bytes, 'image/png');
    await media(s.db, 'finalize_media_upload', { project_id: PROJECT, media_id: m.media_id, idempotency_key: 'fin-style-000' + n });
    return m.media_id;
  };
  const style = await put(await sharp({ create: { width: 64, height: 64, channels: 3, background: '#888' } }).png().toBuffer(), 1);
  const calls = [];
  const images = async ({ prompt, size, references }) => {
    const piece = pieceOf(prompt);
    calls.push({ piece, size, refs: references.length });
    const [w, h] = size.split('x').map(Number);
    // A soft noise texture over the piece colour, so the picture passes the not-blank check and its mean stays the colour.
    const raw = Buffer.alloc(w * h * 3);
    for (let i = 0; i < w * h; i++) { const d = (i * 2654435761 >>> 0) % 13 - 6; for (let c = 0; c < 3; c++) raw[i * 3 + c] = Math.max(0, Math.min(255, COLOR[piece][c] + d)); }
    return { bytes: await sharp(raw, { raw: { width: w, height: h, channels: 3 } }).png().toBuffer(), model: 'fake', size };
  };
  const ctx = { repo: s.repo, owner: users[0], images, storyAtom: { linkMedia: async () => ({ delivered: true, held: false }), raiseFlag: async () => ({}),
    graphFields: async () => ({ style_ref: style, style_line: 'Warm film.', identity: { node: NODE, character_name: 'Ada', appearance: 'Tall.', age: 40, wardrobe: 'grey coat', notable_mark: null } }) } };
  const r = await makeCastCells(ctx, { project_id: PROJECT, workspace_id: WS, node: NODE, run_key: 'r'.repeat(24) });
  assert.deepEqual(calls.slice(0, 2).map(c => c.piece).sort(), ['front', 'portrait']);
  assert.ok(calls.slice(2).every(c => c.refs === 3), 'step 2 takes the style, the front and the portrait');
  assert.deepEqual(r.cells.map(c => c.piece), CAST_CELL_PIECES);
  const links = (await s.repo.media(users[0], 'node_links', { project_id: PROJECT, node: NODE })).links;
  const bySlot = slot => links.find(l => l.slot === slot && !l.is_stale);
  assert.equal(bySlot('cast_turnaround').role, 'sheet');
  const icon = bySlot('cast_turnaround_icon');
  assert.equal(icon.role, 'icon', 'the portrait is the node thumbnail');
  const bytesOfId = async id => s.repo.download((await s.repo.media(users[0], 'media_capability', { project_id: PROJECT, media_id: id })).object_path);
  for (const [slot, piece] of [['cast_turnaround_front', 'front'], ['cast_turnaround_back', 'back'], ['cast_turnaround_icon', 'portrait'], ['cast_turnaround_eyes', 'eyes'],
    ['cast_turnaround_profile_left', 'profile_left'], ['cast_turnaround_profile_right', 'profile_right'], ['cast_turnaround_back_head', 'back_head']]) {
    const got = await mean(await bytesOfId(bySlot(slot).media_id));
    assert.ok(got.every((v, i) => Math.abs(v - COLOR[piece][i]) <= 3), `${slot} is exactly the ${piece} picture: ${got}`);
  }
  const listed = (await s.repo.media(users[0], 'list_media', { project_id: PROJECT })).media.map(m => m.media_id);
  assert.ok(!listed.includes(r.sheet) && !r.cells.some(c => listed.includes(c.media_id)), 'the pictures and the sheet are internal');
});

test('the composed sheet keeps the guide lines between the cells', async () => {
  const cells = await Promise.all(Object.keys(COLOR).map(async piece => ({ piece, bytes: await sharp({ create: { width: 300, height: 300, channels: 3, background: '#fff' } }).png().toBuffer() })));
  const { data, info } = await sharp(await composeCastSheet(cells)).removeAlpha().raw().toBuffer({ resolveWithObject: true });
  const px = (x, y) => data[(y * info.width + x) * 3];
  assert.equal(px(648, 500), 0, 'the front/back line');
  assert.equal(px(CAST_CELLS.front.x, 500), 255);
});
