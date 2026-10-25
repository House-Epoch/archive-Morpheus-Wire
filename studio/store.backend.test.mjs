import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, rm } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { createFileStore, createMemoryStore, createSupabaseStore, createMemoryDb, createStudioStore } from './store.mjs';
import { studioBackend } from './db/client.mjs';

const P = 'project_julie_opening';
const TXT = (text, name = 'script.txt') => ({ name, type: 'text/plain', bytes: Buffer.from(text) });
const sleep = ms => new Promise(r => setTimeout(r, ms));

const BACKENDS = ['file', 'memory', 'supabase'];
const withBackend = async (kind, fn) => {
  if (kind !== 'file') return fn(kind === 'memory' ? createMemoryStore() : createSupabaseStore({ db: createMemoryDb() }));
  const dir = await mkdtemp(path.join(os.tmpdir(), 'studio-backend-'));
  try { await fn(createFileStore(dir)); } finally { await rm(dir, { recursive: true, force: true }); }
};

for (const kind of BACKENDS) {
  test(`${kind} store: attachments keep bytes, text, media link and error; latest document is the newest readable file`, async () => {
    await withBackend(kind, async s => {
      const a = await s.putAttachment('u1', P, TXT('First draft of the scene.', 'a.txt'));
      assert.match(a.id, /^att_[0-9a-f]{16}$/);
      assert.equal(a.kind, 'text');
      assert.equal(a.words, 5);
      const got = await s.getAttachment('u1', P, a.id);
      assert.equal(got.name, 'a.txt');
      assert.equal(got.type, 'text/plain');
      assert.equal(got.size, Buffer.byteLength('First draft of the scene.'));
      assert.equal(Buffer.from(got.bytes).toString('utf8'), 'First draft of the scene.');
      assert.equal(await s.getAttachment('u2', P, a.id), null);
      assert.equal(await s.getAttachment('u1', P, 'att_' + '0'.repeat(16)), null);
      assert.equal(await s.getAttachment('u1', P, '../etc'), null);
      assert.deepEqual(await s.getAttachmentText('u1', P, a.id), { name: 'a.txt', text: 'First draft of the scene.', words: 5 });

      await s.attachMedia('u1', P, a.id, { media_id: 'media_' + 'a'.repeat(32) });
      assert.equal((await s.getAttachment('u1', P, a.id)).media_id, 'media_' + 'a'.repeat(32));
      await s.attachMedia('u1', P, a.id, { media_error: 'media_upload_unavailable' });
      assert.equal((await s.getAttachment('u1', P, a.id)).media_error, 'media_upload_unavailable');
      await assert.rejects(s.attachMedia('u1', P, 'att_' + '1'.repeat(16), { media_id: 'media_x' }), e => e.status === 404);

      await sleep(5);
      const img = await s.putAttachment('u1', P, { name: 'still.png', type: 'image/png', bytes: Buffer.from([137, 80, 78, 71]) });
      assert.equal(img.kind, 'image');
      const b = await s.putAttachment('u1', P, TXT('Second scene text.', 'b.txt'));
      assert.equal((await s.latestDocumentAttachment('u1', P)).id, b.id);
      assert.equal(await s.latestDocumentAttachment('u2', P), null);
      await assert.rejects(s.putAttachment('u1', P, { name: 'x.exe', type: 'application/x-msdownload', bytes: Buffer.from('x') }), e => e.status === 415);
    });
  });

  test(`${kind} store: graph plan round trip; null clears it; per person`, async () => {
    await withBackend(kind, async s => {
      assert.equal(await s.readGraphPlan('u1', P), null);
      const plan = { op: 'add', nodes: [{ id: 'n1' }], turns: 2, at: '2026-10-24T10:00:00.000Z' };
      await s.writeGraphPlan('u1', P, plan);
      assert.deepEqual(await s.readGraphPlan('u1', P), plan);
      assert.equal(await s.readGraphPlan('u2', P), null);
      await s.writeGraphPlan('u1', P, null);
      assert.equal(await s.readGraphPlan('u1', P), null);
      await s.writeGraphPlan('u1', P, null);
      await assert.rejects(s.readGraphPlan('../u', P), e => e.status === 400);
    });
  });

  test(`${kind} store: source round trip with name, words and time; per person`, async () => {
    await withBackend(kind, async s => {
      assert.equal(await s.getSource('u1', P), null);
      assert.deepEqual(await s.putSource('u1', P, { name: '  Pilot  ', text: 'INT. ROOM - DAY\nHello.' }), { name: 'Pilot', words: 5 });
      const got = await s.getSource('u1', P);
      assert.equal(got.name, 'Pilot');
      assert.equal(got.text, 'INT. ROOM - DAY\nHello.');
      assert.equal(got.words, 5);
      assert.ok(!Number.isNaN(Date.parse(got.at)));
      assert.equal(await s.getSource('u2', P), null);
      await assert.rejects(s.putSource('u1', P, { name: 'x', text: '   ' }), e => e.status === 400);
    });
  });

  test(`${kind} store: chat entries keep their order across appends`, async () => {
    await withBackend(kind, async s => {
      await s.appendChat('u1', P, [{ n: 1 }, { n: 2 }]);
      await s.appendChat('u1', P, [{ n: 3 }]);
      await s.appendChat('u1', P, []);
      assert.deepEqual((await s.readChat('u1', P)).map(e => e.n), [1, 2, 3]);
    });
  });
}

test('supabase store: rows are owner-scoped and the bytes sit under user_id/project_id/<id>', async () => {
  const db = createMemoryDb();
  const s = createSupabaseStore({ db });
  const a = await s.putAttachment('u1', P, TXT('hello there'));
  assert.equal(Buffer.from(await db.storage.download('u1/' + P + '/' + a.id)).toString('utf8'), 'hello there');
  assert.equal(await db.storage.download('u2/' + P + '/' + a.id), null);
  const rows = await db.select('studio_attachments', { user_id: 'u1' });
  assert.equal(rows.length, 1);
  assert.equal(rows[0].project_id, P);
  assert.equal(rows[0].body, 'hello there');
  await s.setProject('u1', P, { name: 'Julie', archived: true });
  assert.deepEqual(await db.select('studio_projects', { user_id: 'u2' }), []);
  assert.equal((await s.getProjects('u1'))[P].name, 'Julie');
});

test('supabase store: attachment bytes that are missing from the bucket read as not found', async () => {
  const db = createMemoryDb();
  const s = createSupabaseStore({ db });
  const a = await s.putAttachment('u1', P, TXT('gone soon'));
  await db.storage.remove('u1/' + P + '/' + a.id);
  assert.equal(await s.getAttachment('u1', P, a.id), null);
});

test('studioBackend: Supabase only with both keys set and STUDIO_STORE not file', () => {
  assert.equal(studioBackend({}), 'file');
  assert.equal(studioBackend({ SUPABASE_URL: 'https://example.supabase.co' }), 'file');
  assert.equal(studioBackend({ SUPABASE_URL: 'https://example.supabase.co', SUPABASE_SECRET_KEY: 'k' }), 'supabase');
  assert.equal(studioBackend({ SUPABASE_URL: 'https://example.supabase.co', SUPABASE_SECRET_KEY: 'k', STUDIO_STORE: 'file' }), 'file');
});

test('createStudioStore: the file backend under dir when not selected; the injected db when given', async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'studio-select-'));
  try {
    const file = createStudioStore({ dir, env: {} });
    await file.appendChat('u1', P, [{ a: 1 }]);
    assert.deepEqual(await file.readChat('u1', P), [{ a: 1 }]);
    const cloud = createStudioStore({ dir, env: { SUPABASE_URL: 'https://example.supabase.co', SUPABASE_SECRET_KEY: 'k' }, db: createMemoryDb() });
    assert.deepEqual(await cloud.readChat('u1', P), []);
    await cloud.appendChat('u1', P, [{ b: 2 }]);
    assert.deepEqual(await cloud.readChat('u1', P), [{ b: 2 }]);
    assert.deepEqual(await file.readChat('u1', P), [{ a: 1 }]);
  } finally { await rm(dir, { recursive: true, force: true }); }
});
