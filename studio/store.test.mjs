import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, rm, appendFile, readdir, readFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { createFileStore, createMemoryStore, createSupabaseStore, createMemoryDb, createStudioStore } from './store.mjs';
import { studioBackend } from './db/client.mjs';

const P = 'project_julie_opening';
const withStores = async fn => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'studio-store-'));
  try { await fn(createFileStore(dir), dir); } finally { await rm(dir, { recursive: true, force: true }); }
};
// The three backends share these tests: the file store (dev), the in-memory store, and the Supabase store over the in-memory db.
const BACKENDS = ['file', 'memory', 'supabase'];
// The migrated Supabase schema seeds one legacy conversation for each user/project.
// Model that row in the fake DB so these tests exercise the migrated-schema path.
const createMigratedMemoryDb = () => {
  const db = createMemoryDb();
  return {
    ...db,
    async select(table, where, options) {
      const rows = await db.select(table, where, options);
      if (table !== 'studio_conversations' || where?.id !== 'conversation_legacy' || rows.length) return rows;
      return [{
        id: 'conversation_legacy', user_id: where.user_id, project_id: where.project_id,
        workspace_id: null, title: 'Legacy conversation', output: null, aspect_ratio: null,
        runtime_seconds: null, created_at: '2026-01-01T00:00:00.000Z', updated_at: '2026-01-01T00:00:00.000Z',
      }];
    },
  };
};
const withBackend = async (kind, fn) => {
  if (kind === 'file') return withStores(fn);
  return fn(kind === 'memory' ? createMemoryStore() : createSupabaseStore({ db: createMigratedMemoryDb() }));
};

for (const kind of BACKENDS) {
  test(kind + ' store: append, read, clear', async () => {
    const run = async s => {
      assert.deepEqual(await s.readChat('u1', P), []);
      await s.appendChat('u1', P, [{ role: 'user', content: 'a' }, { role: 'assistant', content: 'b' }]);
      await s.appendChat('u1', P, [{ role: 'user', content: 'c' }]);
      assert.deepEqual((await s.readChat('u1', P)).map(e => e.content), ['a', 'b', 'c']);
      assert.deepEqual(await s.readChat('u2', P), []);
      await s.clearChat('u1', P);
      assert.deepEqual(await s.readChat('u1', P), []);
    };
    await withBackend(kind, run);
  });

  test(kind + ' store: validation rejects traversal', async () => {
    const run = async s => {
      for (const [u, p] of [['u1', '../x'], ['../u', P], ['u1', 'project_../x'], ['', P], ['u1', 'Project_a'], ['a/b', P]]) {
        await assert.rejects(() => s.appendChat(u, p, [{ role: 'user' }]), e => e.status === 400);
        await assert.rejects(() => s.readChat(u, p), e => e.status === 400);
      }
      await assert.rejects(() => s.setProject('u1', '../x', { name: 'n' }), e => e.status === 400);
    };
    await withBackend(kind, run);
  });

  test(kind + ' store: project rename, archive, clear name', async () => {
    const run = async s => {
      assert.deepEqual(await s.getProjects('u1'), {});
      const a = await s.setProject('u1', P, { name: '  Julie  ' });
      assert.equal(a.name, 'Julie');
      assert.ok(a.updated);
      await s.setProject('u1', P, { archived: true });
      let all = await s.getProjects('u1');
      assert.equal(all[P].name, 'Julie');
      assert.equal(all[P].archived, true);
      await s.setProject('u1', P, { name: null, archived: false });
      all = await s.getProjects('u1');
      assert.equal('name' in all[P], false);
      assert.ok(!all[P].archived);
      await s.setProject('u1', P, { name: 'x' });
      await s.setProject('u1', P, { name: '' });
      assert.equal('name' in (await s.getProjects('u1'))[P], false);
      await assert.rejects(() => s.setProject('u1', P, { name: 'x'.repeat(121) }), e => e.status === 400);
      assert.deepEqual(await s.getProjects('u2'), {});
    };
    await withBackend(kind, run);
  });
}

test('file store: corrupt or partial last line is tolerated; writes serialize', async () => {
  await withStores(async (s, dir) => {
    await Promise.all(Array.from({ length: 20 }, (_, i) => s.appendChat('u1', P, [{ role: 'user', content: String(i) }])));
    assert.equal((await s.readChat('u1', P)).length, 20);
    await appendFile(path.join(dir, 'chats', 'u1', P + '.jsonl'), '{"role":"assistant","content":"cut o');
    const got = await s.readChat('u1', P);
    assert.equal(got.length, 20);
    await Promise.all(Array.from({ length: 10 }, (_, i) => s.setProject('u1', 'project_p' + i, { name: 'n' + i })));
    assert.equal(Object.keys(await s.getProjects('u1')).length, 10);
    assert.deepEqual((await readdir(path.join(dir, 'projects'))).sort(), ['u1.json']);
  });
});

for (const kind of BACKENDS) {
  test(`${kind} store: making is comic, storyboard or video, and null clears it`, async () => {
    const run = async s => {
      assert.equal((await s.setProject('u1', P, { making: 'storyboard' })).making, 'storyboard');
      assert.equal((await s.getProjects('u1'))[P].making, 'storyboard');
      await assert.rejects(() => s.setProject('u1', P, { making: 'podcast' }), x => x.status === 400);
      assert.equal((await s.getProjects('u1'))[P].making, 'storyboard', 'a refused value keeps the old one');
      assert.equal((await s.setProject('u1', P, { making: null })).making, undefined);
    };
    await withBackend(kind, run);
  });

  test(`${kind} store: created_at/opened_at are validated ISO strings`, async () => {
    const run = async s => {
      const t = '2026-01-02T03:04:05.000Z';
      await s.setProject('u1', P, { created_at: t });
      const e = await s.setProject('u1', P, { opened_at: '2026-02-03T00:00:00.000Z' });
      assert.equal(e.created_at, t);
      assert.equal(e.opened_at, '2026-02-03T00:00:00.000Z');
      assert.ok(e.updated);
      await assert.rejects(() => s.setProject('u1', P, { opened_at: 'nope' }), x => x.status === 400);
      await assert.rejects(() => s.setProject('u1', P, { created_at: 5 }), x => x.status === 400);
    };
    await withBackend(kind, run);
  });

  test(`${kind} store: comic order round-trip and validation`, async () => {
    const run = async s => {
      const W = 'workspace_comic', W2 = 'workspace_other';
      assert.equal(await s.getComicOrder('u1', P, W), null);
      assert.deepEqual(await s.setComicOrder('u1', P, W, ['media_b', 'media_a']), ['media_b', 'media_a']);
      await s.setComicOrder('u1', P, W2, ['media_c']);
      assert.deepEqual(await s.getComicOrder('u1', P, W), ['media_b', 'media_a']);
      assert.deepEqual(await s.getComicOrder('u1', P, W2), ['media_c']);
      assert.equal(await s.getComicOrder('u2', P, W), null);
      assert.deepEqual(await s.setComicOrder('u1', P, W, []), []);
      assert.deepEqual(await s.getComicOrder('u1', P, W), []);
      const bad = (...a) => assert.rejects(() => s.setComicOrder('u1', P, ...a), e => e.status === 400);
      await bad('bad', ['a']);
      await bad(W, 'a');
      await bad(W, ['a', 'a']);
      await bad(W, ['has space']);
      await bad(W, [1]);
      await bad(W, Array.from({ length: 301 }, (_, i) => 'm' + i));
      await assert.rejects(() => s.getComicOrder('u1', P, 'nope'), e => e.status === 400);
      await s.setComicOrder('u1', P, W, Array.from({ length: 300 }, (_, i) => 'm' + i));
    };
    await withBackend(kind, run);
  });
}

const HELD_NOTE = (n, name = 'Julie') => ({ id: 'held_' + n, name, fields: { age: 'early 30s' }, text: 'She is in her early 30s.', at: '2026-10-24T10:00:00.000Z' });

for (const kind of BACKENDS) {
  test(kind + ' store: held notes read empty, write whole, read back', async () => {
    const run = async s => {
      assert.deepEqual(await s.readHeld('u1', P), []);
      await s.writeHeld('u1', P, [HELD_NOTE(1), HELD_NOTE(2, 'Rosa')]);
      assert.deepEqual((await s.readHeld('u1', P)).map(n => n.id), ['held_1', 'held_2']);
      await s.writeHeld('u1', P, [HELD_NOTE(2, 'Rosa')]);
      assert.deepEqual((await s.readHeld('u1', P)).map(n => n.name), ['Rosa']);
      assert.deepEqual(await s.readHeld('u2', P), []);
      await s.writeHeld('u1', P, []);
      assert.deepEqual(await s.readHeld('u1', P), []);
    };
    await withBackend(kind, run);
  });

  test(kind + ' store: held notes refuse bad ids, too many notes, and bad user or project', async () => {
    const run = async s => {
      await assert.rejects(s.writeHeld('u1', P, [{ id: '../x', name: 'a' }]), /invalid_held/);
      await assert.rejects(s.writeHeld('u1', P, [null]), /invalid_held/);
      await assert.rejects(s.writeHeld('u1', P, 'nope'), /invalid_held/);
      await assert.rejects(s.writeHeld('u1', P, Array.from({ length: 101 }, (_, i) => HELD_NOTE(i + 1))), /invalid_held/);
      await assert.rejects(s.readHeld('../u', P), /invalid_user/);
      await assert.rejects(s.writeHeld('u1', '../x', []), /invalid_project/);
      assert.equal((await s.writeHeld('u1', P, Array.from({ length: 100 }, (_, i) => HELD_NOTE(i + 1)))).length, 100);
    };
    await withBackend(kind, run);
  });
}

test('file store: held notes are one file per person and project, written atomically', async () => {
  await withStores(async (s, dir) => {
    await s.writeHeld('u1', P, [HELD_NOTE(1)]);
    const files = await readdir(path.join(dir, 'held', 'u1'));
    assert.deepEqual(files, [P + '.json']);
    assert.deepEqual(JSON.parse(await readFile(path.join(dir, 'held', 'u1', P + '.json'), 'utf8')).map(n => n.id), ['held_1']);
    assert.deepEqual(files.filter(f => f.endsWith('.tmp')), []);
  });
});
