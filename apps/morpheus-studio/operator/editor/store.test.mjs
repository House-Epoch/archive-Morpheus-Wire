import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdir, mkdtemp, readdir, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createEditorStore } from './store.mjs';
import { createMemoryDb } from '../store.mjs';

// Both backends run the same tests: the file store, and the Supabase store over the in-memory db (its scratch copies live in dir).
const setup = async (kind = 'file') => {
  const dir = await mkdtemp(path.join(tmpdir(), 'ed-store-'));
  const store = kind === 'file' ? createEditorStore(dir) : createEditorStore(dir, { db: createMemoryDb(), scratchDir: path.join(dir, 'scratch') });
  return { dir, store, done: () => rm(dir, { recursive: true, force: true }) };
};
const both = (name, fn) => { for (const kind of ['file', 'supabase']) test(`${kind}: ${name}`, () => fn(kind)); };
const tmpFile = async (dir, text = 'bytes') => { const f = path.join(dir, 'in-' + Math.random().toString(16).slice(2) + '.tmp'); await writeFile(f, text); return f; };
const meta = { name: 'a.mp4', ext: 'mp4', kind: 'video', duration: 4, width: 640, height: 360, has_audio: true, has_video: true, source: 'local' };

both('addMedia moves the file in, indexes it and returns an absolute path', async kind => {
  const { dir, store, done } = await setup(kind);
  const item = await store.addMedia('user-1', meta, await tmpFile(dir));
  assert.match(item.id, /^em_[0-9a-f]{24}$/);
  assert.ok(path.isAbsolute(item.path));
  assert.equal(await readFile(item.path, 'utf8'), 'bytes');
  assert.equal((await store.mediaGet('user-1', item.id)).name, 'a.mp4');
  assert.equal((await store.mediaList('user-1')).length, 1);
  const withMorpheus = await store.addMedia('user-1', { ...meta, source: 'workspace', media_id: 'media_' + 'a'.repeat(32) }, await tmpFile(dir));
  assert.equal((await store.mediaByMorpheusId('user-1', 'media_' + 'a'.repeat(32))).id, withMorpheus.id);
  assert.equal(await store.mediaByMorpheusId('user-1', 'media_' + 'b'.repeat(32)), null);
  await done();
});

both('concurrent adds are serialized and none are lost; no tmp files remain', async kind => {
  const { dir, store, done } = await setup(kind);
  const files = await Promise.all(Array.from({ length: 12 }, (_, i) => tmpFile(dir, 'x' + i)));
  await Promise.all(files.map(f => store.addMedia('u', meta, f)));
  assert.equal((await store.mediaList('u')).length, 12);
  if (kind === 'file') assert.deepEqual((await readdir(path.join(dir, 'editor', 'u'))).filter(f => f.endsWith('.tmp')), []);
  await done();
});

both('timelines, transcripts and renders round trip; per-user isolation', async kind => {
  const { dir, store, done } = await setup(kind);
  const project = 'project_abc';
  assert.equal(await store.loadTimeline('u1', project), null);
  await store.saveTimeline('u1', project, { version: 1 });
  assert.deepEqual(await store.loadTimeline('u1', project), { version: 1 });
  assert.equal(await store.loadTimeline('u2', project), null);
  const em = 'em_' + 'c'.repeat(24);
  await store.saveTranscript('u1', em, { text: 'hi' });
  assert.deepEqual(await store.getTranscript('u1', em), { text: 'hi' });
  assert.equal(await store.getTranscript('u2', em), null);
  // As the render route does: the file is written at renderPath, then recorded.
  const rid = store.newRenderId(), other = store.newRenderId();
  for (const id of [rid, other]) { await mkdir(path.dirname(store.renderPath('u1', id)), { recursive: true }); await writeFile(store.renderPath('u1', id), 'mp4 ' + id); }
  await store.addRender('u1', { id: rid, project, created_at: 'now', duration: 3, size: 9 });
  await store.addRender('u1', { id: other, project: 'project_other', created_at: 'now', duration: 1, size: 1 });
  assert.equal((await store.listRenders('u1', project)).length, 1);
  assert.equal((await store.renderGet('u1', rid)).duration, 3);
  assert.equal(await store.renderGet('u2', rid), null);
  assert.equal(path.basename(store.renderPath('u1', rid)), rid + '.mp4');
  const m = await store.addMedia('u1', meta, await tmpFile(dir));
  assert.equal(await store.mediaGet('u2', m.id), null);
  assert.deepEqual(await store.mediaList('u2'), []);
  await done();
});

both('path traversal is rejected everywhere', async kind => {
  const { dir, store, done } = await setup(kind);
  await assert.rejects(store.mediaList('../x'), { message: 'invalid_user' });
  await assert.rejects(store.mediaList('a/b'), { message: 'invalid_user' });
  await assert.rejects(store.loadTimeline('u', '../../etc'), { message: 'invalid_project' });
  await assert.rejects(store.saveTimeline('u', 'project_x/../y', {}), { message: 'invalid_project' });
  await assert.rejects(store.getTranscript('u', '../em_' + 'a'.repeat(24)), { message: 'invalid_media' });
  await assert.rejects(store.mediaGet('u', '..\\..\\x'), { message: 'invalid_media' });
  await assert.rejects(store.renderGet('u', '../rnd_x'), { message: 'invalid_render' });
  assert.throws(() => store.renderPath('u', 'rnd_' + 'z'.repeat(24)), { message: 'invalid_render' });
  await assert.rejects(store.addMedia('u', { ...meta, ext: '../x' }, await tmpFile(dir)), { message: 'invalid_ext' });
  await assert.rejects(store.addMedia('', meta, await tmpFile(dir)), { message: 'invalid_user' });
  await done();
});
