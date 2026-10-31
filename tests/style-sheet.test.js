import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { readyMedia, media, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { composeStyleSheet, gridFor } from '../src/core/compose/style-sheet.js';

// EJ Q5: the Studio sends the chosen pictures and receives the finished STYLE REFERENCE sheet (behaviour ported from
// cloud-studio studio/style-sheet.mjs). The stored, shown sheet is clean; its banded copy is for generation only.
const WS = 'workspace_trailer';
const solid = (w, h, color) => sharp({ create: { width: w, height: h, channels: 3, background: color } }).png().toBuffer();
const pixel = async (bytes, x, y) => { const { data, info } = await sharp(bytes).raw().toBuffer({ resolveWithObject: true }); const i = (y * info.width + x) * info.channels; return [data[i], data[i + 1], data[i + 2]]; };

test('the grid follows the pictures there are: 1 full, 2 across, 3 in a row, 4 as 2x2, 5-6 as 3x2; 1920x1080', async () => {
  assert.deepEqual([1, 2, 3, 4, 5, 6].map(gridFor), [[1, 1], [2, 1], [3, 1], [2, 2], [3, 2], [3, 2]]);
  const red = await solid(400, 300, '#f00'), blue = await solid(300, 400, '#00f');
  const two = await composeStyleSheet([red, blue]);
  const meta = await sharp(two.bytes).metadata();
  assert.deepEqual([meta.width, meta.height, two.grid.cols, two.grid.rows], [1920, 1080, 2, 1]);
  assert.deepEqual(await pixel(two.bytes, 400, 540), [255, 0, 0], 'the chosen picture fills the first cell');
  assert.deepEqual(await pixel(two.bytes, 1500, 540), [0, 0, 255]);
  assert.deepEqual(await pixel(two.bytes, 2, 2), [11, 11, 11], 'the gap is the sheet background, no band on the clean sheet');
});

test('one picture is kept whole: no crop, no gap, its own aspect ratio, shrunk only past 2048 on the long side, never enlarged', async () => {
  const small = await composeStyleSheet([await solid(300, 200, '#0f0')]);
  assert.deepEqual([small.width, small.height, small.grid.cols, small.grid.rows], [300, 200, 1, 1]);
  assert.deepEqual(await pixel(small.bytes, 0, 0), [0, 255, 0], 'no gap border');
  assert.deepEqual(await pixel(small.bytes, 299, 199), [0, 255, 0]);
  const big = await composeStyleSheet([await solid(4096, 1024, '#00f')]);
  const meta = await sharp(big.bytes).metadata();
  assert.deepEqual([meta.format, meta.width, meta.height, big.width, big.height], ['png', 2048, 512, 2048, 512]);
  const tall = await composeStyleSheet([await solid(1000, 3000, '#f00')]);
  assert.deepEqual([tall.width, tall.height], [683, 2048]);
});

test('compose_style_sheet: chosen media and base64 bytes in, a stored clean sheet and its link step out; a board is refused', async t => {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  const call = (name, args) => s.call(name, args, { client: 'chatgpt' });
  sa.state.tokens.set(s.token, { user_id: users[0] });
  const m = await media(s.db, 'reserve_media_upload', { project_id: PROJECT, filename: 'pick.png', mime_type: 'image/png', size: 1, idempotency_key: 'style-pick-reserve' });
  const pick = await solid(640, 480, '#0a0');
  await s.repo.store(m.object_path, pick, 'image/png');
  await s.db.query("update storage.objects set metadata=jsonb_build_object('size',$1::int,'mimetype','image/png') where name=$2", [pick.length, m.object_path]).catch(() => {});
  await s.db.query("insert into storage.objects(bucket_id,name,metadata) select 'mwcp-media',$1,jsonb_build_object('size',$2::int,'mimetype','image/png') where not exists(select 1 from storage.objects where name=$1)", [m.object_path, pick.length]);
  await s.db.query('update public.mwcp_media set size=$1 where media_id=$2', [pick.length, m.media_id]);
  await media(s.db, 'finalize_media_upload', { project_id: PROJECT, media_id: m.media_id, idempotency_key: 'style-pick-final' });
  const base64 = (await solid(500, 500, '#fa0')).toString('base64');
  const r = await call('compose_style_sheet', { project_id: PROJECT, workspace_id: WS, selected_by_person: true, idempotency_key: 'style-sheet-0001',
    pictures: [{ media_id: m.media_id }, { data_base64: base64, mime_type: 'image/png' }] });
  assert.equal(r.isError, undefined, r.content?.[0]?.text);
  const data = r._meta['mw/payload'];
  assert.deepEqual([data.status, data.width, data.height, data.pictures, data.paid, data.linked], ['ready', 1920, 1080, 2, false, false]);
  assert.deepEqual([data.next_action.arguments.role, data.next_action.arguments.slot, data.next_action.arguments.node], ['style_ref', 'style_reference', WS]);
  const stored = await media(s.db, 'media_capability', { project_id: PROJECT, media_id: data.media_id });
  assert.deepEqual([stored.variant, stored.metadata.kind], ['clean', 'morpheus.style_sheet/v1']);
  const again = await call('compose_style_sheet', { project_id: PROJECT, workspace_id: WS, selected_by_person: true, idempotency_key: 'style-sheet-0001',
    pictures: [{ media_id: m.media_id }, { data_base64: base64, mime_type: 'image/png' }] });
  assert.equal(again._meta['mw/payload'].media_id, data.media_id, 'the same key is the same sheet');
  const board = await readyMedia(s.db, { key: 'reserve-style-board' });
  await s.db.query("update public.mwcp_media set metadata=jsonb_build_object('kind','morpheus.director_board/v1') where media_id=$1", [board.media_id]);
  const refused = await call('compose_style_sheet', { project_id: PROJECT, workspace_id: WS, selected_by_person: true, idempotency_key: 'style-sheet-0002', pictures: [{ media_id: board.media_id }] });
  assert.equal(refused.isError, true);
  assert.match(refused.content[0].text, /board_internal/);
  const junk = await call('compose_style_sheet', { project_id: PROJECT, workspace_id: WS, selected_by_person: true, idempotency_key: 'style-sheet-0003',
    pictures: [{ data_base64: Buffer.from('not a picture at all, just text').toString('base64'), mime_type: 'image/png' }] });
  assert.match(junk.content[0].text, /invalid_style_image/);
});
