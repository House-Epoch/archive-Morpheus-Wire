import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdir, mkdtemp, readFile, rm, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createEditorStore } from './store.mjs';
import { createMemoryDb } from '../store.mjs';

// The Supabase editor store: the bytes live in the bucket, the scratch copy is a cache that is rebuilt when it is missing.
const meta = { name: 'a.mp4', ext: 'mp4', kind: 'video', duration: 4, width: 640, height: 360, has_audio: true, has_video: true, source: 'local' };

const setup = async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'ed-cloud-'));
  const db = createMemoryDb();
  const store = createEditorStore(dir, { db, scratchDir: path.join(dir, 'scratch') });
  const tmpFile = async (text) => { const f = path.join(store.workDir('u1'), 'in-' + Math.random().toString(16).slice(2) + '.tmp'); await mkdir(store.workDir('u1'), { recursive: true }); await writeFile(f, text); return f; };
  return { dir, db, store, tmpFile, done: () => rm(dir, { recursive: true, force: true }) };
};

test('supabase: media bytes go to the bucket; a missing scratch copy is downloaded again', async () => {
  const { db, store, tmpFile, done } = await setup();
  const item = await store.addMedia('u1', meta, await tmpFile('video bytes'));
  assert.equal(Buffer.from(await db.storage.download('u1/editor/media/' + item.id + '.mp4')).toString('utf8'), 'video bytes');
  assert.equal(await db.storage.download('u2/editor/media/' + item.id + '.mp4'), null);
  await rm(item.path, { force: true });
  const again = await store.mediaGet('u1', item.id);
  assert.equal(await readFile(again.path, 'utf8'), 'video bytes');
  await rm(again.path, { force: true });
  const listed = await store.mediaList('u1');
  assert.equal(await readFile(listed[0].path, 'utf8'), 'video bytes');
  assert.equal(await store.mediaGet('u2', item.id), null);
  await done();
});

test('supabase: media rows keep the Morpheus link and project; lookups by Morpheus id work', async () => {
  const { db, store, tmpFile, done } = await setup();
  const mid = 'media_' + 'b'.repeat(32);
  const item = await store.addMedia('u1', { ...meta, source: 'workspace', media_id: mid, project: 'project_abc' }, await tmpFile('x'));
  const [row] = await db.select('studio_editor_media', { user_id: 'u1' });
  assert.equal(row.morpheus_media_id, mid);
  assert.equal(row.project_id, 'project_abc');
  assert.equal((await store.mediaByMorpheusId('u1', mid)).id, item.id);
  assert.equal((await store.mediaList('u1'))[0].media_id, mid);
  await done();
});

test('supabase: a render is uploaded when recorded and its scratch copy is rebuilt for serving', async () => {
  const { db, store, done } = await setup();
  const id = store.newRenderId();
  await mkdir(path.dirname(store.renderPath('u1', id)), { recursive: true });
  await writeFile(store.renderPath('u1', id), 'mp4 render bytes');
  await store.addRender('u1', { id, project: 'project_abc', duration: 2, size: 16 });
  assert.equal(Buffer.from(await db.storage.download('u1/editor/renders/' + id + '.mp4')).toString('utf8'), 'mp4 render bytes');
  await rm(store.renderPath('u1', id), { force: true });
  assert.equal(await store.renderGet('u1', id).then(r => r.duration), 2);
  assert.equal((await stat(store.renderPath('u1', id))).size, 16);
  assert.equal(await store.renderGet('u2', id), null);
  await done();
});
