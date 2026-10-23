import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readdir, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createEditorStore } from './store.mjs';

const setup = async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'ed-store-'));
  return { dir, store: createEditorStore(dir), done: () => rm(dir, { recursive: true, force: true }) };
};
const tmpFile = async (dir, text = 'bytes') => { const f = path.join(dir, 'in-' + Math.random().toString(16).slice(2) + '.tmp'); await writeFile(f, text); return f; };
const meta = { name: 'a.mp4', ext: 'mp4', kind: 'video', duration: 4, width: 640, height: 360, has_audio: true, has_video: true, source: 'local' };

test('addMedia moves the file in, indexes it and returns an absolute path', async () => {
  const { dir, store, done } = await setup();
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

test('concurrent adds are serialized and none are lost; no tmp files remain', async () => {
  const { dir, store, done } = await setup();
  const files = await Promise.all(Array.from({ length: 12 }, (_, i) => tmpFile(dir, 'x' + i)));
  await Promise.all(files.map(f => store.addMedia('u', meta, f)));
  assert.equal((await store.mediaList('u')).length, 12);
  assert.deepEqual((await readdir(path.join(dir, 'editor', 'u'))).filter(f => f.endsWith('.tmp')), []);
  await done();
});

test('timelines, transcripts and renders round trip; per-user isolation', async () => {
  const { dir, store, done } = await setup();
  const project = 'project_abc';
  assert.equal(await store.loadTimeline('u1', project), null);
  await store.saveTimeline('u1', project, { version: 1 });
  assert.deepEqual(await store.loadTimeline('u1', project), { version: 1 });
  assert.equal(await store.loadTimeline('u2', project), null);
  const em = 'em_' + 'c'.repeat(24);
  await store.saveTranscript('u1', em, { text: 'hi' });
  assert.deepEqual(await store.getTranscript('u1', em), { text: 'hi' });
  assert.equal(await store.getTranscript('u2', em), null);
  const rid = store.newRenderId();
  await store.addRender('u1', { id: rid, project, created_at: 'now', duration: 3, size: 9 });
  await store.addRender('u1', { id: store.newRenderId(), project: 'project_other', created_at: 'now', duration: 1, size: 1 });
  assert.equal((await store.listRenders('u1', project)).length, 1);
  assert.equal((await store.renderGet('u1', rid)).duration, 3);
  assert.equal(await store.renderGet('u2', rid), null);
  assert.equal(path.basename(store.renderPath('u1', rid)), rid + '.mp4');
  const m = await store.addMedia('u1', meta, await tmpFile(dir));
  assert.equal(await store.mediaGet('u2', m.id), null);
  assert.deepEqual(await store.mediaList('u2'), []);
  await done();
});

test('path traversal is rejected everywhere', async () => {
  const { dir, store, done } = await setup();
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
