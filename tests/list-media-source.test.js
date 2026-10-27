import test from 'node:test';
import assert from 'node:assert/strict';
import { fixture, media, readyMedia, users, PROJECT } from './helpers.js';

// v20: list_media leaves director board rows out in the SQL itself, before the page is cut (board-policy.js).
const ids = r => r.media.map(m => m.media_id);
async function withKind(db, kind, key) {
  const m = await readyMedia(db, { key });
  await db.query("update public.mwcp_media set metadata=jsonb_build_object('kind',$1::text) where media_id=$2", [kind, m.media_id]);
  return m.media_id;
}

test('list_media at the source: working-kind media and media linked as the board are not rows; a frame and a reference are', async t => {
  const db = await fixture(); t.after(() => db.close());
  const board = await withKind(db, 'morpheus.director_board/v1', 'reserve-kind-board');
  const castSheet = await withKind(db, 'morpheus.cast_sheet/v1', 'reserve-kind-cast');
  const linkedBoard = (await readyMedia(db, { key: 'reserve-linked-board' })).media_id;
  await media(db, 'node_link', { project_id: PROJECT, media_id: linkedBoard, node: 'board_0001', role: 'board', workspace_id: 'workspace_trailer', idempotency_key: 'link-board-src1' });
  const frame = (await readyMedia(db, { key: 'reserve-frame-01' })).media_id;
  await media(db, 'node_link', { project_id: PROJECT, media_id: frame, node: 'time_point_0001', role: 'frame', workspace_id: 'workspace_trailer', idempotency_key: 'link-frame-src1' });
  const reference = (await readyMedia(db, { key: 'reserve-reference1' })).media_id;
  const listed = ids(await media(db, 'list_media', { project_id: PROJECT }));
  assert.deepEqual(listed.sort(), [frame, reference].sort());
  for (const hidden of [board, castSheet, linkedBoard]) assert.ok(!listed.includes(hidden));
  // The page is cut after the filter: a limit of 2 still returns two person-facing rows.
  assert.equal((await media(db, 'list_media', { project_id: PROJECT, limit: 2 })).media.length, 2);
  assert.deepEqual(ids(await media(db, 'list_media', { project_id: PROJECT }, users[1])), [], 'another person sees none of it');
});

test('the other media actions still answer through the v14 gateway', async t => {
  const db = await fixture(); t.after(() => db.close());
  const m = await readyMedia(db, { key: 'reserve-capab-01' });
  assert.equal((await media(db, 'media_capability', { project_id: PROJECT, media_id: m.media_id })).media_id, m.media_id);
});
